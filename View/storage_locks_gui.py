""" Storageの管理ファイルと、本体ファイルの状態をPySide6で同時に観察する。
"""
import argparse
from collections.abc import Callable
from contextlib import ExitStack
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from portalocker.exceptions import LockException
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QCloseEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QGridLayout,
    QGroupBox,
    QHeaderView,
    QLabel,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from UseCase.sample_storage import StorageObservation, StorageSample
from UseCase.storage import EditRevokedError
from View.storage_folder_page import StorageFinalizationPage

_OPERATION_ERRORS = (OSError, ValueError, LockException, EditRevokedError)


class StorageLocksWindow(QMainWindow):
    """ ガードをボタン操作の間で保持し、実ファイルの変化と競合の理由を表示する。
    """

    def __init__(self, directory: Path):
        super().__init__()
        self._sample = StorageSample(directory)
        self._rows: tuple[StorageObservation, ...] = ()
        self.setWindowTitle("Storageのガード・編集権・確定")
        self.resize(1120, 790)

        # 本体、短時間のガード、編集者の登録を別の行で表示する。行を選ぶと実際の内容を読める。
        self._table = QTableWidget(4, 3)
        self._table.setHorizontalHeaderLabels(("観察するもの", "ファイル", "保存領域からの相対パス"))
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().hide()
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setStretchLastSection(True)
        self._table.currentCellChanged.connect(self._show_detail)
        self._table.setMinimumHeight(145)

        self._detail = QPlainTextEdit()
        self._detail.setReadOnly(True)
        self._events = QPlainTextEdit()
        self._events.setReadOnly(True)
        self._events.setMaximumBlockCount(300)
        split = QSplitter(Qt.Orientation.Horizontal)
        split.addWidget(self._text_panel("選択行の内容", self._detail))
        split.addWidget(self._text_panel("操作と競合の履歴", self._events))
        split.setSizes([490, 590])

        # 競合の再現と本体への直接操作を同じ画面に置き、管理用ロックの範囲を比較する。
        file_box = QGroupBox("ファイルの読み書き")
        file_layout = QGridLayout(file_box)
        self._file = QPushButton()
        self._file.clicked.connect(self._toggle_file)
        probe_file = QPushButton("別の窓口で同じファイルのガードを試す")
        probe_file.clicked.connect(self._probe_file)
        write_direct = QPushButton("データ本体へ直接追記")
        write_direct.clicked.connect(self._write_direct)
        file_layout.addWidget(self._file, 0, 0)
        file_layout.addWidget(probe_file, 0, 1)
        file_layout.addWidget(write_direct, 0, 2)

        # 編集権だけを持つ状態と、保存確定の短いOS排他を、利用者が止めて見比べられるようにする。
        edit_box = QGroupBox("フォルダの編集と保存確定")
        edit_layout = QGridLayout(edit_box)
        self._edit = QPushButton()
        self._edit.clicked.connect(self._toggle_edit)
        self._probe_edit_button = QPushButton("別の窓口で同じフォルダの編集を試す")
        self._probe_edit_button.clicked.connect(self._probe_edit)
        self._commit = QPushButton()
        self._commit.clicked.connect(self._toggle_commit)
        edit_layout.addWidget(self._edit, 0, 0)
        edit_layout.addWidget(self._probe_edit_button, 0, 1)
        edit_layout.addWidget(self._commit, 0, 2)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.addWidget(QLabel(f"保存領域  {self._sample.root}"))
        layout.addWidget(file_box)
        layout.addWidget(edit_box)
        self._state = QLabel()
        self._state.setWordWrap(True)
        layout.addWidget(self._state)
        layout.addWidget(self._table)
        layout.addWidget(split, 1)
        refresh = QPushButton("実ファイルの状態を再読")
        refresh.clicked.connect(self._refresh)
        layout.addWidget(refresh)
        self._finalization = StorageFinalizationPage(self._sample.finalization, sample=self._sample.finalization)
        tabs = QTabWidget()
        tabs.addTab(content, "ガードと編集権")
        tabs.addTab(self._finalization, "確定と参照専用")
        tabs.currentChanged.connect(self._refresh_finalization)
        self.setCentralWidget(tabs)

        self._refresh()
        self._table.selectRow(0)

    @staticmethod
    def _text_panel(title: str, text: QPlainTextEdit) -> QGroupBox:
        panel = QGroupBox(title)
        QVBoxLayout(panel).addWidget(text)
        return panel

    def _action(self, operation: Callable[[], None], success: str):
        # 実際の取得に失敗した理由をそのまま履歴へ出し、試行後の実ファイルも読み直す。
        try:
            operation()
        except _OPERATION_ERRORS as error:
            self._events.appendPlainText(f"{type(error).__name__}｜{error}")
        else:
            self._events.appendPlainText(success)
        self._refresh()

    def _toggle_file(self):
        if self._sample.file_held:
            self._action(self._sample.release_file, "ファイル用 .lock を解放しました。")
        else:
            self._action(self._sample.acquire_file, "ファイル用 .lock を取得しました。排他の対象は管理用ファイルです。")
            self._table.selectRow(1)

    def _probe_file(self):
        self._action(self._sample.probe_file, "別の窓口でガードを取得できました。確認後に解放しました。")

    def _write_direct(self):
        self._action(self._sample.write_direct, "管理用ガードを通さず、データ本体への追記に成功しました。")
        self._table.selectRow(0)

    def _toggle_edit(self):
        if self._sample.editing:
            self._action(self._sample.finish_edit, "編集を終了し、所有者JSONの登録を解放しました。")
        else:
            self._action(self._sample.start_edit, "編集権を取得しました。待機中は所有者JSONが残ります。")
            self._table.selectRow(3)

    def _probe_edit(self):
        self._action(self._sample.probe_edit, "別の窓口で編集権を取得できました。確認後に解放しました。")

    def _toggle_commit(self):
        if self._sample.committing:
            self._action(self._sample.finish_commit, "保存が終わり、保存確定時の .lock を解放しました。編集権は残ります。")
        else:
            self._action(self._sample.begin_commit, "保存確定のガードを取得しました。観察できるよう、保存を完了するまで保持します。")
            self._table.selectRow(2)

    def _refresh(self):
        # 状態は実ファイルから表示する。ガードの存在と、この窓口が保持している権利を上段と一覧で区別する。
        sample = self._sample
        self._rows = sample.observations()
        for row, observation in enumerate(self._rows):
            path = observation.path
            values = (
                observation.label,
                "あり" if path is not None else "なし",
                path.relative_to(sample.root).as_posix() if path is not None else "",
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column == 1 and path is not None:
                    item.setForeground(QColor("#144b34"))
                    item.setBackground(QColor("#d5f1e3"))
                self._table.setItem(row, column, item)

        self._file.setText("ファイル用ガードを解放" if sample.file_held else "ファイル用ガードを取得")
        self._edit.setText("編集権を解放" if sample.editing else "編集権を取得")
        self._commit.setText("保存してガードを解放" if sample.committing else "保存確定ガードを保持")
        self._commit.setEnabled(sample.editing)

        # 保存確定中に同じ編集ガードを取り直すと、このイベントループ自身が待ってしまう。
        self._edit.setEnabled(not sample.committing)
        self._probe_edit_button.setEnabled(not sample.committing)
        guard = "保持中" if sample.file_held else "未取得"
        edit = "編集中" if sample.editing else "未取得"
        commit = "保持中" if sample.committing else "未取得"
        status = f"この窓口の状態｜ファイル用ガード {guard}　編集権 {edit}　保存確定ガード {commit}"
        if sample.committing:
            status += "。保存して解放すると、別の窓口からフォルダ編集を試せます。"
        self._state.setText(status)
        self._show_detail()
        self._finalization.set_change_allowed(not (sample.file_held or sample.committing))

    def _refresh_finalization(self, index: int):
        if index == 1:
            self._finalization.refresh()

    def _show_detail(self):
        row = self._table.currentRow()
        if 0 <= row < len(self._rows):
            item = self._rows[row]
            self._detail.setPlainText(f"{item.path}\n\n{item.content}" if item.path is not None else item.content)

    def closeEvent(self, event: QCloseEvent):
        # 未完了で閉じても、保存確定ガード、編集権、ファイル用ガードを片付ける。
        try:
            self._sample.close()
        except _OPERATION_ERRORS as error:
            print(f"Storageサンプルの終了時にエラーが発生しました。{error}", file=sys.stderr)
        # 一覧画面から同じウィンドウを開き直したときも、解放後の状態を表示する。
        self._refresh()
        super().closeEvent(event)


def run(directory: Path | None = None) -> int:
    """ 出力先を省略した場合は、ウィンドウが閉じるまで一時領域を維持する。
    """
    with ExitStack() as stack:
        if directory is None:
            directory = Path(stack.enter_context(TemporaryDirectory(prefix="dml-"))) / "storage"
        app = QApplication([])
        window = StorageLocksWindow(directory)
        window.show()
        try:
            return app.exec()
        finally:
            window.close()


def main():
    parser = argparse.ArgumentParser(description="PySide6でStorageのガード・編集権・確定を観察する")
    parser.add_argument("directory", nargs="?", type=Path, help="結果を残す新規出力先")
    arguments = parser.parse_args()
    raise SystemExit(run(arguments.directory))


if __name__ == "__main__":
    main()
