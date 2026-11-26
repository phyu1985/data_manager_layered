""" PySide6で、比較・対象選択・反映待ちを確認するための実行例。
"""
import argparse
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from portalocker.exceptions import LockException
from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QFormLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from UseCase.batch_preparation import BatchPreparationUseCase
from UseCase.data_group import DataGroupUseCase
from UseCase.end_to_end import run as run_workflow
from UseCase.sample_preparation import block_sample_info, disable_sample_output, prepare_batch_sample, prepare_group_sample
from UseCase.sample_analysis_session import prepare as prepare_analysis
from UseCase.storage import EditRevokedError, find_storage_root
from View.analysis_session import AnalysisWindow
from View.session_flow_gui import SessionFlowWindow
from View.storage_locks_gui import StorageLocksWindow

_WORK_ERRORS = (OSError, ValueError, LockException, EditRevokedError)


def result_table(headers: tuple[str, ...]) -> QTableWidget:
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setAlternatingRowColors(True)
    table.setWordWrap(True)
    table.verticalHeader().hide()
    header = table.horizontalHeader()
    header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    header.setStretchLastSection(True)
    return table


def set_row(table: QTableWidget, row: int, values: tuple[str, ...], *, start_column: int = 0):
    for index, value in enumerate(values, start=start_column):
        item = QTableWidgetItem(value)
        item.setToolTip(value)
        table.setItem(row, index, item)


class ComparisonPage(QWidget):
    """ 全工程の戻り値を、初回と再解析の二列で比較する。
    """

    def __init__(self, directory: Path):
        super().__init__()
        self._directory = directory
        self._run_number = 0

        # 標準値を表示し、条件だけを変えて同じサンプル入力で再実行できるようにする。
        self._first = QSpinBox()
        self._second = QSpinBox()
        for field, value in ((self._first, 10), (self._second, 18)):
            field.setRange(-10000, 10000)
            field.setValue(value)
        form = QFormLayout()
        form.addRow("初回のしきい値", self._first)
        form.addRow("再解析のしきい値", self._second)

        execute = QPushButton("加工・解析・帳票出力を実行")
        execute.clicked.connect(self._execute)
        self._table = result_table(("項目", "初回解析", "再解析"))
        self._report = QLabel()
        self._report.setWordWrap(True)
        self._report.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._log = QPlainTextEdit()
        self._log.setReadOnly(True)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(execute)
        layout.addWidget(self._table, 2)
        layout.addWidget(self._report)
        layout.addWidget(self._log, 2)

    def _execute(self):
        # 実行ごとに別の出力先を使う。処理と保存は既存UseCaseに渡し、画面は通知と戻り値を表示する。
        self._run_number += 1
        destination = self._directory / f"run-{self._run_number:02}"
        self._table.setRowCount(0)
        self._report.clear()
        self._log.clear()
        try:
            result = run_workflow(
                destination,
                first_threshold=self._first.value(),
                second_threshold=self._second.value(),
                on_progress=self._log.appendPlainText,
            )
        except _WORK_ERRORS as error:
            self._log.appendPlainText(f"処理を中断しました。{error}")
            return

        # 同じ項目を横に並べ、しきい値を変えた結果を見比べる。
        first, second = result.first, result.second
        rows = (
            ("しきい値", f"{first.threshold:g}", f"{second.threshold:g}"),
            ("超過件数", str(first.exceeded_count), str(second.exceeded_count)),
            ("平均値", f"{first.mean_value:g}", f"{second.mean_value:g}"),
            ("最大値", f"{first.max_value:g}", f"{second.max_value:g}"),
            ("確認順", " → ".join(first.order), " → ".join(second.order)),
        )
        self._table.setRowCount(len(rows))
        for row, values in enumerate(rows):
            set_row(self._table, row, values)
        self._report.setText(f"保存した帳票  {result.report_path}")


class BatchPage(QWidget):
    """ 一覧の選択と、処理ごとの保存結果・スキップ理由を並べて表示する。
    """

    def __init__(self, directory: Path):
        super().__init__()
        self._settings = prepare_batch_sample(directory)
        self._batch = BatchPreparationUseCase(self._settings)
        self._batch.load([self._settings.datasets_directory / name for name in ("ready", "invalid", "changed", "excluded")])

        # 読み込み時点の条件でチェックを設定する。手動で対象を外して処理結果を比べられる。
        self._table = result_table(("選択", "対象", "倍率", "出力設定", "結果", "保存ファイル", "詳細"))
        self._checks: dict[Path, QCheckBox] = {}
        self._table.setRowCount(len(self._batch.sessions))
        for index, session in enumerate(self._batch.sessions):
            check = QCheckBox()
            check.setAccessibleName(f"{session.directory.name} を加工対象にする")
            check.setChecked(session.settings.generate_output)
            check.setEnabled(session.settings.generate_output)
            self._checks[session.directory] = check
            self._table.setCellWidget(index, 0, check)

        self._simulate = QPushButton("別の操作で changed の出力設定を無効にする")
        self._simulate.clicked.connect(self._change_settings)
        execute = QPushButton("チェックした対象を加工")
        execute.clicked.connect(self._process)
        self._status = QLabel()
        self._status.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.addWidget(self._table)
        layout.addWidget(self._simulate)
        layout.addWidget(execute)
        layout.addWidget(self._status)
        self._show_results()

    def _change_settings(self):
        # 別の編集操作だけで保存値を変更し、一覧側の古い選択は処理前の再読まで維持する。
        try:
            disable_sample_output(self._settings, self._settings.datasets_directory / "changed")
        except _WORK_ERRORS as error:
            self._status.setText(str(error))
            return
        self._simulate.setEnabled(False)
        self._status.setText("changed の設定を保存しました。加工時に一覧と保存済みの設定を照合します。")

    def _process(self):
        # チェックしたものだけを選び、UseCaseへ一覧の順番で渡す。条件は各対象の処理直前に再確認される。
        checked = {directory for directory, check in self._checks.items() if check.isChecked()}
        selected = self._batch.select(
            lambda session: session.directory in checked and session.measurements is None and session.settings.generate_output,
        )
        if not selected:
            self._status.setText("加工できる未処理の対象をチェックしてください。")
            return
        for target in selected:
            self._batch.process(target)

        self._show_results()
        processed = sum(result.status == "processed" for result in self._batch.results)
        skipped = sum(result.status == "skipped" for result in self._batch.results)
        failed = sum(result.status == "failed" for result in self._batch.results)
        self._status.setText(f"加工済み {processed} 件｜スキップ {skipped} 件｜失敗 {failed} 件")

    def _show_results(self):
        # 保存に成功した測定値はSessionから、失敗とスキップの根拠はUseCaseの戻り値から表示する。
        results = {result.directory: result for result in self._batch.results}
        labels = {"processed": "加工済み", "skipped": "スキップ", "failed": "失敗"}
        for index, session in enumerate(self._batch.sessions):
            result = results.get(session.directory)
            status = "未処理" if session.settings.generate_output else "対象外"
            if session.measurements is not None:
                status = "加工済み"
            if result is not None:
                status = labels[result.status]
            detail = result.reason if result is not None else None
            if session.measurements is not None:
                detail = "測定値 " + ", ".join(f"{row.value:g}" for row in session.measurements)
            set_row(
                self._table,
                index,
                (
                    session.directory.name,
                    f"{session.settings.gain:g}",
                    "有効" if session.settings.generate_output else "無効",
                    status,
                    ", ".join(result.saved_files) if result is not None else "",
                    detail or "",
                ),
                start_column=1,
            )
            if session.measurements is not None or not session.settings.generate_output:
                self._checks[session.directory].setChecked(False)
                self._checks[session.directory].setEnabled(False)
        self._table.resizeRowsToContents()


class GroupPage(QWidget):
    """ データ保存と管理情報の反映を別々に表示し、反映待ちから再試行する。
    """

    def __init__(self, directory: Path):
        super().__init__()
        self._group, self._settings = prepare_group_sample(directory)
        self._targets = tuple(self._settings.datasets_directory / name for name in ("sample01", "sample02"))
        self._table = result_table(("対象", "保存ファイル", "管理info", "進捗", "詳細"))
        self._table.setRowCount(len(self._targets))
        for row, target in enumerate(self._targets):
            set_row(self._table, row, (target.name, "", "未反映", "未処理", ""))

        self._execute = QPushButton("加工し、sample02 の管理info反映だけ失敗させる")
        self._execute.clicked.connect(self._process)
        self._retry = QPushButton("sample02 の管理infoだけ再反映")
        self._retry.clicked.connect(self._refresh)
        self._retry.setEnabled(False)
        self._status = QLabel()
        self._status.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.addWidget(self._table)
        layout.addWidget(self._execute)
        layout.addWidget(self._retry)
        layout.addWidget(self._status)

    def _process(self):
        # 先に通常の加工を行い、二件目だけ管理ファイルを書けない状況にして双方の進捗を表示する。
        try:
            with DataGroupUseCase.open(self._group, self._settings) as group:
                group.load(self._targets)
                group.select(lambda session: session.measurements is None)
                group.process(self._targets[0])
                with block_sample_info(self._group):
                    group.process(self._targets[1])
                self._show_progress(group)
        except _WORK_ERRORS as error:
            self._status.setText(str(error))
            return
        self._execute.setEnabled(False)
        if self._retry.isEnabled():
            self._status.setText("sample02 は測定JSONLを保存済みです。管理infoの反映だけを再試行できます。")
        else:
            self._status.setText("画面の進捗と詳細で、各対象の処理結果を確認できます。")

    def _refresh(self):
        # 次のボタン操作では編集権を取り直し、保存済みデータから管理infoだけを更新する。
        target = self._targets[1]
        try:
            with DataGroupUseCase.open(self._group, self._settings) as group:
                group.refresh_info(target)
                self._show_progress(group)
        except _WORK_ERRORS as error:
            self._status.setText(str(error))
            return
        self._status.setText("管理infoを更新しました。保存済みの測定値を使い、加工は繰り返しません。")

    def _show_progress(self, group: DataGroupUseCase):
        # 画面だけの成功マークにせず、保存されたinfoと進捗の両方を読み直す。
        progress = group.load_progress().datasets
        info = group.load_info().datasets
        for row, target in enumerate(self._targets):
            entry = progress.get(target.name)
            if entry is None:
                continue
            set_row(
                self._table,
                row,
                (
                    target.name,
                    ", ".join(entry.saved_files),
                    "反映済み" if target.name in info else "未反映",
                    {"processed": "完了", "info_pending": "反映待ち", "failed": "失敗", "skipped": "スキップ", "running": "処理中"}[entry.status],
                    entry.reason or "",
                ),
            )
        second = progress.get(self._targets[1].name)
        self._retry.setEnabled(second is not None and second.status == "info_pending")
        self._table.resizeRowsToContents()


class SampleWindow(QMainWindow):
    """ 処理結果と、編集・ログインの実行例を開く窓口をまとめる。
    """

    def __init__(self, directory: Path):
        super().__init__()
        self._directory = directory
        self._editor: AnalysisWindow | None = None
        self._storage_window: StorageLocksWindow | None = None
        self._login_window: SessionFlowWindow | None = None
        self.setWindowTitle("DataManager 実行例")
        self.resize(1060, 620)

        tabs = QTabWidget()
        tabs.addTab(ComparisonPage(directory / "comparison"), "解析結果の比較")
        tabs.addTab(BatchPage(directory / "batch"), "対象を選んで逐次加工")
        tabs.addTab(GroupPage(directory / "group"), "グループの保存と反映")
        open_editor = QPushButton("画面をまたぐ編集セッションを開く")
        open_editor.clicked.connect(self._open_editor)
        open_storage = QPushButton("Storageのガードと編集権を観察する")
        open_storage.clicked.connect(self._open_storage)
        open_login = QPushButton("画面をまたぐログインと二重ログインを試す")
        open_login.clicked.connect(self._open_login)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.addWidget(tabs)
        layout.addWidget(open_editor)
        layout.addWidget(open_storage)
        layout.addWidget(open_login)
        self.setCentralWidget(content)

    def _open_editor(self):
        # 別ウィンドウには既存のセッション例を使い、メイン画面から繰り返し開けるようにする。
        if self._editor is None:
            try:
                context, workspace = prepare_analysis(self._directory / "editing")
            except _WORK_ERRORS as error:
                self.statusBar().showMessage(str(error))
                return
            self._editor = AnalysisWindow(context, workspace)
        self._editor.show()
        self._editor.activateWindow()

    def _open_storage(self):
        # 独立したサンプル領域を用意し、親を閉じるまでは同じ観察窓口を使う。
        if self._storage_window is None:
            try:
                self._storage_window = StorageLocksWindow(self._directory / "storage")
            except _WORK_ERRORS as error:
                self.statusBar().showMessage(str(error))
                return
        self._storage_window.show()
        self._storage_window.activateWindow()

    def _open_login(self):
        # 架空のアカウントを用意するのは初回だけ。閉じるたびにログアウトするので同じ窓口を使える。
        if self._login_window is None:
            try:
                self._login_window = SessionFlowWindow(self._directory / "login")
            except _WORK_ERRORS as error:
                self.statusBar().showMessage(str(error))
                return
        self._login_window.show()
        self._login_window.activateWindow()

    def closeEvent(self, event: QCloseEvent):
        if self._login_window is not None:
            self._login_window.close()
        if self._storage_window is not None:
            self._storage_window.close()
        if self._editor is not None:
            self._editor.close()
        super().closeEvent(event)


def main():
    """ 引数なしで一時領域のGUIを開き、出力先を指定すると結果を残す。
    """
    parser = argparse.ArgumentParser(description="解析・加工・グループ管理のPySide6実行例")
    parser.add_argument("directory", nargs="?", type=Path, help="結果を残す新規出力先")
    arguments = parser.parse_args()

    # ウィンドウ群がファイルを使っている間だけ、一時出力先を保持する。
    with ExitStack() as stack:
        directory = arguments.directory
        if directory is None:
            directory = Path(stack.enter_context(TemporaryDirectory(prefix="dml-"))) / "gui"
        directory = directory.resolve()
        if directory.exists() or find_storage_root(directory.parent) is not None:
            parser.error("既存の保存領域の外に、新規の出力先を指定してください")
        directory.mkdir(parents=True, exist_ok=False)
        app = QApplication([])
        window = SampleWindow(directory)
        window.show()
        try:
            code = app.exec()
        finally:
            window.close()
    raise SystemExit(code)


if __name__ == "__main__":
    main()
