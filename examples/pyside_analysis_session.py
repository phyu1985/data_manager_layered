""" 二つのQWidgetで一つの解析編集を引き継ぐ。測定値はすべて実行例の架空データ。
"""
import argparse
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from portalocker.exceptions import LockException
from pydantic import BaseModel
from PySide6.QtCore import Signal
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QApplication, QLabel, QMainWindow, QPushButton, QStackedWidget, QVBoxLayout, QWidget

from DataManager.application_settings import ApplicationSettings
from DataManager.storage import EditConflictError, EditRevokedError, Storage
from Domain.analysis import analyze_readings
from Domain.models import AnalysisPresets, Measurement, Settings
from Domain.results import AnalysisResult
from UseCase.analysis import AnalysisWorkspace, apply_analysis_result
from UseCase.application_context import AppContext

_WORK_ERRORS = (OSError, ValueError, LockException, EditRevokedError)


class AnalysisSession(BaseModel):
    """ 二つの画面が参照する編集中の値と、確認画面に渡す解析結果。
    """

    presets: AnalysisPresets
    result: AnalysisResult | None = None


class DemoContext(AppContext):
    """ 実行例のAppContextに、現在の解析作業を一件だけ追加する。
    """

    analysis: AnalysisSession | None = None


class CalculateAnalysis:
    """ 解析画面の操作を受け、現在の入力から確認順を計算する。
    """

    def run(self, presets: AnalysisPresets) -> AnalysisResult:
        return analyze_readings(presets)


class SaveReview:
    """ 確認順を編集値へ反映し、測定行の保存を作業中のWorkspaceへ委ねる。
    """

    def run(self, workspace: AnalysisWorkspace, presets: AnalysisPresets, result: AnalysisResult):
        # 元の順序を取っておき、保存に失敗したら同じ解析結果で再試行できるよう戻す。
        original_rows = presets.measurements
        apply_analysis_result(presets, result)
        try:
            workspace.save_measurements(presets, overwrite=True)
        except _WORK_ERRORS:
            presets.measurements = original_rows
            raise


class AnalysisPage(QWidget):
    """ 解析を計算し、ユーザーが確認に進める状態になったときだけ通知する。
    """

    next_requested = Signal()
    failed = Signal(str)

    def __init__(self, context: DemoContext):
        super().__init__()
        self._context = context

        # ウィジェット作成時に一度だけ作る。画面へ戻っても、そのインスタンスを使い続ける。
        self._use_case = CalculateAnalysis()
        button = QPushButton("解析して結果確認へ")
        button.clicked.connect(self._calculate)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("解析"))
        layout.addWidget(QLabel("しきい値に近い測定から、確認する順序を計算します。"))
        layout.addWidget(button)
        layout.addStretch()

    def _calculate(self):
        # 作業開始時に登録した同じPresetsを使い、計算結果だけを次の画面へ渡す。
        work = self._context.analysis
        if work is None:
            return
        try:
            work.result = self._use_case.run(work.presets)
        except ValueError as error:
            self.failed.emit(str(error))
            return
        self.next_requested.emit()


class ReviewPage(QWidget):
    """ AppContextの解析結果を表示し、確認順の保存が成功したら作業終了を通知する。
    """

    back_requested = Signal()
    saved = Signal()
    failed = Signal(str)

    def __init__(self, context: DemoContext, workspace: AnalysisWorkspace):
        super().__init__()
        self._context = context
        self._workspace = workspace

        # 確認画面も作成時にユースケースを一つ持つ。保存には開始時と同じWorkspaceを使う。
        self._use_case = SaveReview()
        self._summary = QLabel()
        save = QPushButton("確認順を保存して完了")
        back = QPushButton("解析画面へ戻る")
        save.clicked.connect(self._save)
        back.clicked.connect(self.back_requested.emit)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("結果確認"))
        layout.addWidget(self._summary)
        layout.addWidget(save)
        layout.addWidget(back)
        layout.addStretch()

    def refresh(self):
        # 画面を切り替える直前に、先ほどの計算でAppContextへ置いた結果を表示する。
        work = self._context.analysis
        if work is None or work.result is None:
            return
        summary = work.result.summary
        order = " → ".join(summary.order)
        self._summary.setText(f"しきい値 {summary.threshold:g}｜確認順 {order}")

    def _save(self):
        # 保存失敗時は確認画面と編集中の状態を残す。成功したときだけ外側へ終了を知らせる。
        work = self._context.analysis
        if work is None or work.result is None:
            return
        try:
            self._use_case.run(self._workspace, work.presets, work.result)
        except _WORK_ERRORS as error:
            self.failed.emit(str(error))
            return
        self.saved.emit()


class AnalysisWindow(QMainWindow):
    """ 編集の開始・終了と画面遷移を管理し、作業データをAppContextへ預ける。
    """

    def __init__(self, context: DemoContext, workspace: AnalysisWorkspace):
        super().__init__()
        self._context = context
        self._workspace = workspace
        self._storage = Storage.discover(workspace.directory)
        self._edit_scope = ExitStack()
        self.setWindowTitle("解析作業の編集セッション")
        self.resize(640, 380)

        # 開始・解析・確認の各ページを最初に作る。切替時には表示するページだけを変える。
        self._pages = QStackedWidget()
        self._home = QWidget()
        start = QPushButton("解析を開始")
        start.clicked.connect(self._start_work)
        home_layout = QVBoxLayout(self._home)
        home_layout.addWidget(QLabel("解析を開始すると、完了または取消まで編集権を保持します。"))
        home_layout.addWidget(start)
        home_layout.addStretch()
        self._analysis_page = AnalysisPage(context)
        self._review_page = ReviewPage(context, workspace)
        self._pages.addWidget(self._home)
        self._pages.addWidget(self._analysis_page)
        self._pages.addWidget(self._review_page)

        # 各スロットが戻った後もQtが次の操作を受け付けるよう、遷移と終了はシグナルで受け取る。
        self._analysis_page.next_requested.connect(self._show_review)
        self._review_page.back_requested.connect(self._show_analysis)
        self._review_page.saved.connect(self._finish_work)

        # どのページからでも、別のWorkspaceが同じフォルダの編集権を取れるか試せるようにする。
        probe = QPushButton("別の作業窓口から編集を試す")
        probe.clicked.connect(self._probe_edit)
        self._cancel = QPushButton("作業を取り消す")
        self._cancel.clicked.connect(self._cancel_work)
        self._cancel.setEnabled(False)
        self._owner = QLabel("編集中の作業はありません")
        self._status = QLabel()
        self._status.setWordWrap(True)
        self._analysis_page.failed.connect(self._status.setText)
        self._review_page.failed.connect(self._status.setText)

        central = QWidget()
        layout = QVBoxLayout(central)
        path_label = QLabel(f"対象フォルダ  {workspace.directory}")
        path_label.setWordWrap(True)
        layout.addWidget(path_label)
        layout.addWidget(self._pages, 1)
        layout.addWidget(self._owner)
        layout.addWidget(probe)
        layout.addWidget(self._cancel)
        layout.addWidget(self._status)
        self.setCentralWidget(central)

    def _start_work(self):
        # 作業開始の一度だけeditに入る。初期表示の準備に失敗したらpendingの終了で編集権を返す。
        if self._context.analysis is not None:
            return
        try:
            with ExitStack() as pending:
                presets = pending.enter_context(self._workspace.edit())
                owner = self._storage.editor(self._workspace.directory)
                if owner is None:
                    raise EditRevokedError("編集権の登録を確認できません")
                self._context.analysis = AnalysisSession(presets=presets)

                # 準備に成功したら終了処理をウィンドウ側へ移す。このスロットが戻っても権利が残る。
                self._edit_scope = pending.pop_all()
        except _WORK_ERRORS as error:
            self._status.setText(str(error))
            return

        self._owner.setText(f"編集権を保持中（開始時のセッションID {owner.session_id[:8]}）")
        self._cancel.setEnabled(True)
        self._status.setText("")
        self._show_analysis()

    def _show_analysis(self):
        # 戻った場合も、AppContextの作業とExitStackを保持したまま表示だけを切り替える。
        self._pages.setCurrentWidget(self._analysis_page)

    def _show_review(self):
        # AppContextにある同じ作業の結果を表示する。
        # Workspace.load()も内部で編集権を取得するため、編集中に呼ぶと自分の作業と競合する。
        self._review_page.refresh()
        self._pages.setCurrentWidget(self._review_page)

    def _probe_edit(self):
        # 同じWorkspaceの二重呼び出しでなく、独立した窓口から共有側の編集権に競合させる。
        try:
            with AnalysisWorkspace(self._workspace.directory).edit():
                pass
        except EditConflictError:
            self._status.setText("別の作業窓口は拒否されました。先に開いた編集権が残っています。")
        except _WORK_ERRORS as error:
            self._status.setText(str(error))
        else:
            self._status.setText("別の作業窓口でも編集を開始できました。確認用の編集は終了しました。")

    def _finish_work(self):
        self._return_home("確認順を保存し、編集権を解放しました。")

    def _cancel_work(self):
        self._return_home("作業を取り消し、編集権を解放しました。")

    def _return_home(self, message: str):
        # 作業の終了操作でだけスコープを閉じる。Homeから次の独立した作業を開始できる。
        try:
            self.release_work()
        except _WORK_ERRORS as error:
            message = f"編集の終了時にエラーが発生しました。{error}"
        self._owner.setText("編集中の作業はありません")
        self._cancel.setEnabled(False)
        self._status.setText(message)
        self._pages.setCurrentWidget(self._home)

    def release_work(self):
        """ 編集コンテキストを閉じ、画面間で共有した作業の参照を外す。
        """
        try:
            self._edit_scope.close()
        finally:
            self._context.analysis = None

    def closeEvent(self, event: QCloseEvent):
        # ウィンドウを閉じる操作も作業終了として扱う。
        self._return_home("")
        super().closeEvent(event)


def prepare(root: Path) -> tuple[DemoContext, AnalysisWorkspace]:
    """ 新規フォルダに架空の測定行を作り、画面が共有するContextとWorkspaceを返す。
    """
    # 実データへ保存しないよう、実行例専用の領域で初期データを一度だけ保存する。
    root = root.resolve()
    if Storage.find(root.parent) is not None:
        raise ValueError("既存の保存領域の外にある新規フォルダを指定してください")
    root.mkdir(parents=True, exist_ok=False)
    Storage.initialize(root)
    workspace = AnalysisWorkspace(root / "analysis")
    workspace.save_initial(
        AnalysisPresets(
            threshold=10,
            gain=1,
            measurements=[
                Measurement(measurement_id="A", value=30),
                Measurement(measurement_id="B", value=12),
                Measurement(measurement_id="C", value=4),
            ],
        ),
    )

    # 設定と未開始の作業状態をまとめ、二つのページへ同じContextを渡せるようにする。
    settings = ApplicationSettings(
        accounts_directory=root / "accounts",
        datasets_directory=root,
        default_settings=Settings(threshold=10),
    )
    return DemoContext(settings=settings), workspace


def run(root: Path) -> int:
    """ Qtのメインイベントループで実行例を動かす。
    """
    context, workspace = prepare(root)
    app = QApplication([])
    window = AnalysisWindow(context, workspace)
    window.show()

    # イベントループは一度だけ実行する。編集中かどうかは、その中で処理するボタン操作が決める。
    try:
        return app.exec()
    finally:
        window.release_work()


def main():
    """ 引数なしでは一時領域を使い、指定された場合は保存結果を残す。
    """
    parser = argparse.ArgumentParser(description="PySide6の画面をまたぐ解析編集セッション")
    parser.add_argument("directory", type=Path, nargs="?", help="保存結果を残すための新規フォルダ")
    arguments = parser.parse_args()
    if arguments.directory is not None:
        raise SystemExit(run(arguments.directory))

    with TemporaryDirectory(prefix="dml-") as temporary:
        result = run(Path(temporary) / "gui")
    raise SystemExit(result)


if __name__ == "__main__":
    main()
