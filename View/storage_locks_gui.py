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
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from UseCase.sample_storage import StorageFinalizationSample, StorageObservation, StorageSample
from UseCase.storage import EditRevokedError, StorageFinalizedError

_OPERATION_ERRORS = (OSError, ValueError, LockException, EditRevokedError)


class StorageFinalizationPage(QWidget):
    """ 工事とグループをツリーで選び、確定状態と実際の読み書きの結果を表示する。
    """

    def __init__(self, sample: StorageFinalizationSample):
        super().__init__()
        self._sample = sample
        self._allow_change = True
        self._ancestors: dict[Path, Path | None] = {}

        # 同じ画面で兄弟と子の状態を比べる。フォルダ名は実験用のルートからの階層を表示する。
        self._tree = QTreeWidget()
        self._tree.setHeaderLabels(("フォルダ", "書き込み", "確定フォルダ"))
        self._tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._tree.header().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self._tree.header().setStretchLastSection(True)
        self._items: dict[QTreeWidgetItem, Path] = {}
        parents: dict[Path, QTreeWidgetItem] = {}
        for path in sample.directories:
            item = QTreeWidgetItem((sample.display_path(path).split("/")[-1],))
            parent = parents.get(path.parent)
            if parent is None:
                self._tree.addTopLevelItem(item)
            else:
                parent.addChild(item)
            parents[path] = item
            self._items[item] = path
        self._tree.expandAll()

        self._finalize = QPushButton("選択したフォルダを確定")
        self._finalize.clicked.connect(lambda: self._change(finalized=True))
        self._unfinalize = QPushButton("選択したフォルダの確定を解除")
        self._unfinalize.clicked.connect(lambda: self._change(finalized=False))
        read = QPushButton("結果を読み込む")
        read.clicked.connect(lambda: self._attempt("読み込み", self._read))
        save = QPushButton("結果を上書きする")
        save.clicked.connect(lambda: self._attempt("上書き", self._overwrite))
        create = QPushButton("配下にファイルを新規作成")
        create.clicked.connect(lambda: self._attempt("新規作成", self._create))
        refresh = QPushButton("確定状態を再読")
        refresh.clicked.connect(self.refresh)

        # 確定後も試行ボタンを使えるようにする。成功・拒否の判定は実際のRepositoryが行う。
        buttons = QGridLayout()
        for column, (top, bottom) in enumerate(((self._finalize, read), (self._unfinalize, save), (refresh, create))):
            buttons.addWidget(top, 0, column)
            buttons.addWidget(bottom, 1, column)

        self._condition = QLabel()
        self._condition.setWordWrap(True)
        self._events = QPlainTextEdit()
        self._events.setReadOnly(True)
        self._events.setMaximumBlockCount(200)
        layout = QVBoxLayout(self)
        layout.addWidget(self._tree, 1)
        layout.addLayout(buttons)
        layout.addWidget(self._condition)
        layout.addWidget(QLabel("読み書きと確定の結果"))
        layout.addWidget(self._events, 1)

        self._tree.currentItemChanged.connect(self._update_actions)
        self._tree.setCurrentItem(parents[sample.directories[0]])
        self.refresh()

    def set_change_allowed(self, allowed: bool):
        # 前のタブが共有ガードを保持したまま確定変更を待つと、同じQtイベントループでは解放できない。
        self._allow_change = allowed
        self._update_actions()

    def _selected_path(self) -> Path | None:
        item = self._tree.currentItem()
        return self._items.get(item) if item is not None else None

    def _update_actions(self):
        path = self._selected_path()
        loaded = path is not None and path in self._ancestors
        ancestor = self._ancestors.get(path) if path is not None else None
        own = path is not None and ancestor == path
        self._finalize.setEnabled(self._allow_change and loaded and not own)
        self._unfinalize.setEnabled(self._allow_change and own)
        if not self._allow_change:
            self._condition.setText("確定・解除するには、「ガードと編集権」タブで保持中のガードを解放してください。")
        elif ancestor is not None and not own:
            self._condition.setText("このフォルダは親の確定で読み取り専用です。解除する場合は確定元を選択してください。")
        else:
            self._condition.setText("")

    def refresh(self):
        # 画面内のフラグで判定せず、各行に実際のStorageが返した確定元を表示する。
        self._ancestors.clear()
        try:
            for item, path in self._items.items():
                ancestor = self._sample.finalized_ancestor(path)
                self._ancestors[path] = ancestor
                item.setText(1, "読み取り専用" if ancestor is not None else "書き込み可")
                item.setText(2, self._sample.display_path(ancestor) if ancestor is not None else "")
                item.setForeground(1, QColor("#8c3913") if ancestor is not None else self.palette().text())
        except _OPERATION_ERRORS as error:
            self._events.appendPlainText(f"確定状態を確認できません｜{error}")
            for item in self._items:
                item.setText(1, "確認できません")
                item.setText(2, "")
            self._ancestors.clear()
        self._update_actions()

    def _attempt(self, action: str, operation: Callable[[Path], str]):
        directory = self._selected_path()
        if directory is None:
            return
        name = self._sample.display_path(directory)
        try:
            detail = operation(directory)
        except StorageFinalizedError as error:
            self._events.appendPlainText(f"{action}を拒否｜{name}\n{error}")
        except _OPERATION_ERRORS as error:
            self._events.appendPlainText(f"{action}に失敗｜{name}\n{error}")
        else:
            self._events.appendPlainText(f"{action}に成功｜{detail}")
        self.refresh()

    def _change(self, *, finalized: bool):
        def apply(directory: Path) -> str:
            self._sample.change_finalization(directory, finalized=finalized)
            return self._sample.display_path(directory)

        self._attempt("確定" if finalized else "解除", apply)

    def _read(self, directory: Path) -> str:
        revision = self._sample.read_result(directory)
        return f"{self._sample.display_path(directory / '結果.json')}（更新回数 {revision}）"

    def _overwrite(self, directory: Path) -> str:
        revision = self._sample.overwrite_result(directory)
        return f"{self._sample.display_path(directory / '結果.json')}（更新回数 {revision}）"

    def _create(self, directory: Path) -> str:
        return self._sample.display_path(self._sample.create_result(directory))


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
        self._finalization = StorageFinalizationPage(self._sample.finalization)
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
