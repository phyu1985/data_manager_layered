""" PySide6の画面をまたぐログインと、同じ利用者の二重ログイン拒否を確認する。
"""
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from portalocker.exceptions import LockException
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QLabel,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from UseCase.login import LoginConflictError, LoginUseCase
from UseCase.preparation import PreparationEditor, analyze, process
from UseCase.sample_session import prepare_sample_session
from UseCase.storage import EditRevokedError


_USER_ID = "yamada"
_FLOW_ERRORS = (OSError, ValueError, LockException, EditRevokedError, LoginConflictError)


class SessionFlowWindow(QMainWindow):
    """ 操作ごとの画面遷移を受け持ち、ログインと編集作業の終了時期を管理する。
    """

    def __init__(self, directory: Path):
        super().__init__()
        self._context, self._directory, self._password = prepare_sample_session(directory)
        self._login = LoginUseCase(self._context.settings)
        self._login_scope = ExitStack()
        self._work_scope = ExitStack()
        self._editor: PreparationEditor | None = None
        self.setWindowTitle("PySide6で画面をまたぐログイン")
        self.resize(720, 480)

        # ログイン画面と前準備画面は表示だけを切り替える。両方を管理する親ウィンドウは残す。
        self._login_page = QWidget()
        login_button = QPushButton(f"サンプル利用者 {_USER_ID} でログイン")
        login_button.clicked.connect(self._log_in)
        login_layout = QVBoxLayout(self._login_page)
        login_layout.addWidget(login_button)

        self._preparation_page = QWidget()
        self._start = QPushButton("前準備を開始")
        self._start.clicked.connect(self._start_work)
        self._open_child = QPushButton("加工・解析の子画面を開く")
        self._open_child.clicked.connect(self._show_child)
        self._finish = QPushButton("前準備の作業を終了")
        self._finish.clicked.connect(self._finish_work)
        self._logout_button = QPushButton("ログアウト")
        self._logout_button.clicked.connect(self._log_out)
        preparation_layout = QVBoxLayout(self._preparation_page)
        for button in (self._start, self._open_child, self._finish, self._logout_button):
            preparation_layout.addWidget(button)

        self._pages = QStackedWidget()
        self._pages.addWidget(self._login_page)
        self._pages.addWidget(self._preparation_page)

        # 子画面もQtの同じイベントループに任せる。子画面を閉じても、前準備やログインは続く。
        self._child = QDialog(self)
        self._child.setWindowTitle("加工・解析")
        self._child_status = QLabel()
        self._child_status.setWordWrap(True)
        run_button = QPushButton("加工・解析して保存")
        run_button.clicked.connect(self._process_and_save)
        child_probe = QPushButton("別の窓口で同じIDのログインを試す")
        child_probe.clicked.connect(self._probe_login)
        back = QPushButton("前準備に戻る")
        back.clicked.connect(self._child.close)
        child_layout = QVBoxLayout(self._child)
        for widget in (self._child_status, run_button, child_probe, back):
            child_layout.addWidget(widget)
        self._child.resize(480, 190)

        # どの段階でも同じボタンで排他を確かめ、結果と実ファイルの所在を見比べられるようにする。
        self._state = QLabel()
        self._lock_file = QLabel()
        self._lock_file.setWordWrap(True)
        probe = QPushButton("別の窓口で同じIDのログインを試す")
        probe.clicked.connect(self._probe_login)
        self._history = QPlainTextEdit()
        self._history.setReadOnly(True)

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.addWidget(self._state)
        layout.addWidget(self._lock_file)
        layout.addWidget(self._pages)
        layout.addWidget(probe)
        layout.addWidget(QLabel("操作とログインの結果"))
        layout.addWidget(self._history, 1)
        self.setCentralWidget(central)
        self._refresh()

    def _log_in(self):
        # 同じウィンドウでログイン操作が再度呼ばれても、保持中のスタックを上書きしない。
        if self._context.login is not None:
            return

        try:
            # ログイン成立までは一時スタックに終了処理を任せる。ロック取得後に初期化が
            # 失敗しても、pop_all() に達する前なら、この with を抜けるときにロックを解放する。
            with ExitStack() as pending:
                # open() はコンテキストマネージャーを作る。enter_context() がそれに入ると、
                # 認証して同じユーザーIDのOSロックを取得し、open() は yield で一時停止する。
                # enter_context() は渡された LoginSession を返し、open() を抜ける処理を登録する。
                session = pending.enter_context(self._login.open(_USER_ID, self._password))

                # 前準備画面や子画面が同じ利用者を参照できるよう、認証済みの情報を共有する。
                # ロックの寿命は、この参照と別に ExitStack に登録した終了処理が管理する。
                self._context.login = session

                # pop_all() は登録した終了処理を実行せず、新しい ExitStack に移す。
                # pending は空になるので、この with を抜けても open() は yield の位置で待つ。
                # 親ウィンドウが保持したスタックを _log_out() で close() すると、
                # open() の後始末が進み、そこでOSロックが解放される。
                self._login_scope = pending.pop_all()
        except _FLOW_ERRORS as error:
            # 認証失敗や同じIDとの競合時は、エラーを表示してログイン画面にとどまる。
            self._record(f"ログインできませんでした。{error}")
            return

        # 前準備へ切り替えてスロットを抜ける。以降の操作もQtの同じイベントループで受ける。
        self._pages.setCurrentWidget(self._preparation_page)
        self._record(f"{session.user.name}でログインし、前準備画面に移りました。")

    def _start_work(self):
        # ログインの内側で独立した編集権を取る。子画面と前準備画面は同じ編集データを使う。
        if self._context.login is None or self._editor is not None:
            return
        try:
            with ExitStack() as pending:
                editor = pending.enter_context(PreparationEditor.open(self._context.settings, self._directory))
                self._context.preparation = editor.session
                self._editor = editor
                self._work_scope = pending.pop_all()
        except _FLOW_ERRORS as error:
            self._record(f"前準備を開始できませんでした。{error}")
            return
        self._record(f"{editor.session.directory.name} の編集権を取得しました。")

    def _show_child(self):
        login = self._context.login
        preparation = self._context.preparation
        if login is None or preparation is None:
            return

        # show()は表示を依頼してすぐに戻る。ログインも編集権も親のExitStackが保持し続ける。
        self._child_status.setText(f"{login.user.name}でログイン中｜作業対象 {preparation.directory.name}")
        self._child.show()
        self._child.activateWindow()
        self._record("加工・解析の子画面を開きました。前準備と同じログイン・作業データを引き継ぎます。")

    def _process_and_save(self):
        # 同じ作業データをUseCaseへ渡し、結果を今回の編集権で保存する。
        editor = self._editor
        session = self._context.preparation
        if editor is None or session is None:
            return
        try:
            process(session)
            summary = analyze(session)
            saved_files = editor.save(session)
        except _FLOW_ERRORS as error:
            message = f"加工・解析または保存に失敗しました。{error}"
        else:
            message = f"確認順 {' → '.join(summary.order)}｜保存 {'、'.join(saved_files) or '差分なし'}"
        self._child_status.setText(message)
        self._record(message)

    def _probe_login(self):
        # 別インスタンスで同じ共有先へ認証・ロック取得に進む。画面側のログイン状態で拒否を再現しない。
        # 取得できた場合は結果確認だけなので、その場で閉じて本来のログイン状態には手を加えない。
        try:
            with LoginUseCase(self._context.settings).open(_USER_ID, self._password):
                pass
        except LoginConflictError as error:
            message = f"別の窓口｜拒否（LoginConflictError） {error}"
        except _FLOW_ERRORS as error:
            message = f"別の窓口｜確認に失敗しました。{error}"
        else:
            message = "別の窓口｜ログイン成功。確認用のログインは終了しました。"
        if self._child.isVisible():
            self._child_status.setText(message)
        self._record(message)

    def _release_work(self):
        # 子画面の操作を先に止め、作業の終了処理と共有参照の片付けを同じ場所で行う。
        self._child.close()
        try:
            self._work_scope.close()
        finally:
            self._editor = None
            self._context.preparation = None

    def _finish_work(self):
        # 編集権だけを返す。続けて別窓口のログインを試すと、まだ拒否されることを確認できる。
        try:
            self._release_work()
        except _FLOW_ERRORS as error:
            self._record(f"作業終了時にエラーが発生しました。{error}")
        else:
            self._record("前準備の作業を終了しました。ログインは継続中です。")

    def _log_out(self):
        # 途中の作業を先に閉じる。作業の終了に失敗しても、ログアウトの終了処理は必ず実行する。
        try:
            try:
                self._release_work()
            finally:
                self._login_scope.close()
        except _FLOW_ERRORS as error:
            message = f"ログアウト処理中にエラーが発生しました。{error}"
        else:
            message = "ログアウトしました。同じIDで再試行できます。"
        finally:
            self._context.login = None
            self._pages.setCurrentWidget(self._login_page)
        self._record(message)

    def _record(self, message: str):
        self._history.appendPlainText(message)
        self._refresh()

    def _refresh(self):
        login = self._context.login
        working = self._editor is not None
        account = f"ログイン中 {login.user.name}（{login.user.user_id}）" if login is not None else "未ログイン"
        self._state.setText(f"{account}｜{'編集中' if working else '作業なし'}")
        self._start.setEnabled(not working)
        self._open_child.setEnabled(working)
        self._finish.setEnabled(working)

        # 固定名のファイルはログアウト後にも残る。競合の有無は、上のボタンで実際に取得して確かめる。
        directory = self._context.settings.accounts_directory / "login_locks"
        names = "、".join(path.name for path in sorted(directory.glob("*.lock"))) or "まだ作成されていません"
        self._lock_file.setText(f"ログイン用ファイル（accounts/login_locks）\n{names}")

    def closeEvent(self, event: QCloseEvent):
        # ウィンドウ終了もログアウトと同じ経路を通る。再度開いた場合はログイン画面から始める。
        if self._context.login is not None:
            self._log_out()
        super().closeEvent(event)


def main():
    """ 引数なしで、一時領域を使うログイン実行例を起動する。
    """
    with TemporaryDirectory(prefix="dml-") as temporary:
        app = QApplication([])
        window = SessionFlowWindow(Path(temporary) / "session")
        window.show()
        try:
            result = app.exec()
        finally:
            # QApplication.quit()でイベントループが終了する場合も、一時領域を消す前にロックを閉じる。
            window.close()
    raise SystemExit(result)


if __name__ == "__main__":
    main()
