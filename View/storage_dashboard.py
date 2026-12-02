""" 保存領域の確定・作業者と、共有先へのログイン状況を一覧にする。
"""
import argparse
from collections.abc import Callable
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from portalocker.exceptions import LockException
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFileDialog,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from UseCase.login import LoginUseCase
from UseCase.sample_session import prepare_sample_session
from UseCase.sample_storage import StorageFinalizationSample, prepare_dashboard_folders
from UseCase.storage_dashboard import StorageFolders, observe_login_locks, observe_login_locks_in
from View.storage_folder_page import StorageFinalizationPage


class LoginStatusPage(QWidget):
    """ ロックを試した結果と、取得者の診断情報を同じ行に表示する。
    """

    def __init__(self,
        accounts_directory: Path | None = None,
        *,
        lock_directory: Path | None = None,
        logout_sample: Callable[[], None] | None = None,
    ):
        super().__init__()
        self._accounts_directory = accounts_directory
        self._directory = accounts_directory / "login_locks" if accounts_directory is not None else lock_directory
        self._sample_logout: QPushButton | None = None
        self._table = QTableWidget(0, 5)
        self._table.setHorizontalHeaderLabels(("ユーザーID", "ログイン状況", "端末", "PID", "取得時刻"))
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.verticalHeader().hide()
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setStretchLastSection(True)

        self._status = QLabel()
        self._status.setWordWrap(True)
        refresh = QPushButton("ログイン状況を再読")
        refresh.clicked.connect(self.refresh)
        layout = QVBoxLayout(self)
        self._source = QLabel()
        self._source.setWordWrap(True)
        self._source.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        choose = QPushButton("ロック格納フォルダを選ぶ")
        choose.clicked.connect(self._select_directory)
        source = QHBoxLayout()
        source.addWidget(self._source, 1)
        source.addWidget(choose)
        layout.addLayout(source)
        layout.addWidget(self._table, 1)
        layout.addWidget(self._status)
        layout.addWidget(refresh)
        if logout_sample is not None:
            logout = QPushButton("見本ユーザーをログアウト")

            def close_sample():
                try:
                    logout_sample()
                except (OSError, RuntimeError, LockException) as error:
                    self._status.setText(f"ログアウト処理でエラーが発生しました。{error}")
                else:
                    logout.setEnabled(False)
                    self.refresh()

            logout.clicked.connect(close_sample)
            layout.addWidget(logout)
            self._sample_logout = logout

        self._show_source()

    def _show_source(self):
        self._source.setText(f"ログイン用ロック  {self._directory}" if self._directory is not None else "ログイン用のロック格納フォルダを選択してください。")

    def _select_directory(self):
        selected = QFileDialog.getExistingDirectory(self, "ログイン用 .lock の格納フォルダ", str(self._directory or ""))
        if not selected:
            return
        try:
            directory = Path(selected).resolve()
            if not directory.is_dir():
                raise NotADirectoryError(f"ロック格納フォルダを開けません: {directory}")
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "ロック格納フォルダを変更できません", str(error))
            return

        # 選択したフォルダを直接読む。accountsを起点に探す初期設定とは別の参照先になる。
        self._accounts_directory = None
        self._directory = directory
        if self._sample_logout is not None:
            self._sample_logout.hide()
        self._show_source()
        self.refresh()

    def refresh(self):
        self._table.setRowCount(0)
        directory = self._directory
        if directory is None:
            return
        try:
            accounts = self._accounts_directory
            entries = observe_login_locks(accounts) if accounts is not None else observe_login_locks_in(directory)
        except OSError as error:
            self._status.setText(f"ログイン状況を確認できません。{error}")
            return

        labels = {"active": "ログイン中", "residual": "残存ファイル", "unknown": "確認不可"}
        self._table.setRowCount(len(entries))
        for row, entry in enumerate(entries):
            info = entry.info
            values = (
                entry.user_id or "ID不明",
                labels[entry.state],
                info.host if info is not None else "",
                str(info.process_id) if info is not None else "",
                info.acquired_at.astimezone().strftime("%Y-%m-%d %H:%M:%S %Z") if info is not None else "",
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(f"{entry.path}\n{entry.detail}" if entry.detail else str(entry.path))
                self._table.setItem(row, column, item)
        self._status.setText(
            "残存ファイル行の端末・時刻は、最後に取得したときの記録です。"
            if any(entry.state == "residual" for entry in entries)
            else "" if entries else "ログイン用のロックファイルはありません。",
        )


class StorageDashboard(QMainWindow):
    """ 保存領域とログインを独立したタブで確認する。
    """

    def __init__(self,
        folders: StorageFolders | None = None,
        accounts_directory: Path | None = None,
        *,
        lock_directory: Path | None = None,
        sample: StorageFinalizationSample | None = None,
        logout_sample: Callable[[], None] | None = None,
    ):
        super().__init__()
        self.setWindowTitle("Storageの作業・ログイン状況")
        self.resize(1080, 650)
        folder_tab = QWidget()
        self._folder_layout = QVBoxLayout(folder_tab)
        self._folder_source = QLabel("保存ルートを選択してください。")
        self._folder_source.setWordWrap(True)
        self._folder_source.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        choose = QPushButton("保存ルートを選ぶ")
        choose.clicked.connect(self._select_storage_root)
        source = QHBoxLayout()
        source.addWidget(self._folder_source, 1)
        source.addWidget(choose)
        self._folder_layout.addLayout(source)
        self._folder_root: Path | None = None
        self._folders: StorageFinalizationPage | None = None
        if folders is not None:
            self._show_folders(folders, sample=sample)
        else:
            self._folder_layout.addStretch()

        self._logins = LoginStatusPage(accounts_directory, lock_directory=lock_directory, logout_sample=logout_sample)
        tabs = QTabWidget()
        tabs.addTab(folder_tab, "確定と参照専用")
        tabs.addTab(self._logins, "ログイン状況")
        tabs.currentChanged.connect(self._refresh_tab)
        self.setCentralWidget(tabs)

        # 手動の再読と同じ経路を使い、開いている間は両方の一覧を1分ごとに読み直す。
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setInterval(60_000)
        self._refresh_timer.timeout.connect(self._refresh_all)
        self._refresh_timer.start()

    def _select_storage_root(self):
        selected = QFileDialog.getExistingDirectory(self, "storage.json のある保存ルート", str(self._folder_root or ""))
        if not selected:
            return
        try:
            folders = StorageFolders.open(Path(selected))
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "保存ルートを変更できません", str(error))
            return
        self._show_folders(folders)

    def _show_folders(self, folders: StorageFolders, *, sample: StorageFinalizationSample | None = None):
        # 新しい保存領域を開けたときだけツリーを差し替える。ログインタブの参照先はそのまま使う。
        page = StorageFinalizationPage(folders, sample=sample)
        old = self._folders
        if old is not None:
            self._folder_layout.removeWidget(old)
            old.hide()
            old.setParent(None)
            old.deleteLater()
        elif self._folder_layout.count() > 1:
            self._folder_layout.takeAt(1)

        self._folders = page
        self._folder_root = folders.root
        self._folder_source.setText(f"保存ルート  {folders.root}")
        self._folder_layout.addWidget(page, 1)

    def _refresh_all(self):
        if self.isVisible():
            if self._folders is not None:
                self._folders.refresh()
            self._logins.refresh()

    def _refresh_tab(self, index: int):
        if index == 0:
            if self._folders is not None:
                self._folders.refresh()
        else:
            self._logins.refresh()


def main():
    parser = argparse.ArgumentParser(description="PySide6で確定・作業者・ログイン状況を確認")
    parser.add_argument("--storage-root", type=Path, help="既存のstorage.jsonがある保存ルート")
    login_source = parser.add_mutually_exclusive_group()
    login_source.add_argument("--login-lock-directory", type=Path, help="ログイン用 .lock が入るフォルダ")
    login_source.add_argument("--accounts-directory", type=Path, help="既存のaccountsフォルダ")
    arguments = parser.parse_args()
    storage_root: Path | None = arguments.storage_root
    accounts_directory: Path | None = arguments.accounts_directory
    lock_directory: Path | None = arguments.login_lock_directory

    with ExitStack() as stack:
        app = QApplication([])
        if storage_root is None and accounts_directory is None and lock_directory is None:
            temp = Path(stack.enter_context(TemporaryDirectory(prefix="dml-dashboard-")))
            sample = prepare_dashboard_folders(temp / "A工事", stack)
            context, _, password = prepare_sample_session(temp / "login")
            login = stack.enter_context(ExitStack())
            login.enter_context(LoginUseCase(context.settings).open("yamada", password))
            window = StorageDashboard(sample, context.settings.accounts_directory, sample=sample, logout_sample=login.close)
        else:
            try:
                folders = StorageFolders.open(storage_root) if storage_root is not None else None
                if accounts_directory is not None:
                    accounts_directory = accounts_directory.resolve()
                    if not accounts_directory.is_dir():
                        raise NotADirectoryError(f"アカウント共有先が見つかりません: {accounts_directory}")
                if lock_directory is not None:
                    lock_directory = lock_directory.resolve()
                    if not lock_directory.is_dir():
                        raise NotADirectoryError(f"ロック格納フォルダが見つかりません: {lock_directory}")
            except (OSError, ValueError) as error:
                parser.error(str(error))
            window = StorageDashboard(folders, accounts_directory, lock_directory=lock_directory)
        window.show()
        result = app.exec()
    raise SystemExit(result)


if __name__ == "__main__":
    main()
