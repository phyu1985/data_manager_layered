""" 確定と参照専用のフォルダ一覧を表示する。
"""
from collections.abc import Callable
from pathlib import Path

from portalocker.exceptions import LockException
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QGridLayout,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from UseCase.sample_storage import StorageFinalizationSample
from UseCase.storage import EditConflictError, EditRevokedError, StorageFinalizedError
from UseCase.storage_dashboard import StorageFolders


_OPERATION_ERRORS = (OSError, ValueError, LockException, EditRevokedError)


class StorageFinalizationPage(QWidget):
    """ 工事とグループをツリーで選び、確定状態と実際の読み書きの結果を表示する。
    """

    def __init__(self, folders: StorageFolders, *, sample: StorageFinalizationSample | None = None):
        super().__init__()
        self._folders = folders
        self._sample = sample
        self._allow_change = True
        self._write_buttons: tuple[QPushButton, ...] = ()
        self._ancestors: dict[Path, Path | None] = {}

        # 同じ画面で兄弟と子の状態を比べる。フォルダ名は実験用のルートからの階層を表示する。
        self._tree = QTreeWidget()
        self._tree.setHeaderLabels(("フォルダ", "書き込み", "確定元", "作業者", "作業ホスト", "編集開始"))
        self._tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._tree.header().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self._tree.header().setStretchLastSection(True)
        self._items: dict[QTreeWidgetItem, Path] = {}
        self._expanded: set[Path] = set()
        root = self._add_folder(folders.root)
        if sample is not None:
            parents = {folders.root: root}
            for path in sample.directories[1:]:
                parents[path] = self._add_folder(path, parent=parents[path.parent])
            self._tree.expandAll()
        else:
            self._tree.itemExpanded.connect(self._load_children)

        self._finalize = QPushButton("選択したフォルダを確定")
        self._finalize.clicked.connect(lambda: self._change(finalized=True))
        self._unfinalize = QPushButton("選択したフォルダの確定を解除")
        self._unfinalize.clicked.connect(lambda: self._change(finalized=False))
        refresh = QPushButton("フォルダ状態を再読")
        refresh.clicked.connect(self.refresh)
        buttons = QGridLayout()
        for column, button in enumerate((self._finalize, self._unfinalize, refresh)):
            buttons.addWidget(button, 0, column)

        # 書込み試行は架空データの表示時だけ提供する。
        if sample is not None:
            read = QPushButton("結果を読み込む")
            read.clicked.connect(lambda: self._attempt("読み込み", lambda path: self._result(path, sample.read_result(path))))
            save = QPushButton("結果を上書きする")
            save.clicked.connect(lambda: self._attempt("上書き", lambda path: self._result(path, sample.overwrite_result(path))))
            create = QPushButton("配下にファイルを新規作成")
            create.clicked.connect(lambda: self._attempt("新規作成", lambda path: folders.display_path(sample.create_result(path))))
            self._write_buttons = (save, create)
            for column, button in enumerate((read, save, create)):
                buttons.addWidget(button, 1, column)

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
        self._tree.setCurrentItem(root)
        if sample is None:
            root.setExpanded(True)
        self.refresh()

    def _add_folder(self, path: Path, *, parent: QTreeWidgetItem | None = None) -> QTreeWidgetItem:
        item = QTreeWidgetItem((self._folders.display_path(path) if parent is None else path.name,))
        if self._sample is None:
            item.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)
        if parent is None:
            self._tree.addTopLevelItem(item)
        else:
            parent.addChild(item)
        self._items[item] = path
        return item

    def _load_children(self, item: QTreeWidgetItem):
        directory = self._items[item]
        if directory not in self._expanded:
            self._expanded.add(directory)
            self.refresh()

    def _discover_children(self, item: QTreeWidgetItem, directory: Path):
        try:
            children = self._folders.children(directory)
        except _OPERATION_ERRORS as error:
            self._events.appendPlainText(f"フォルダを確認できません｜{directory}\n{error}")
            return
        listed = {
            self._items[child]: child for index in range(item.childCount())
            if (child := item.child(index)) is not None
        }
        for path in listed.keys() - set(children):
            item.removeChild(listed[path])
            for node, descendant in tuple(self._items.items()):
                if descendant.is_relative_to(path):
                    del self._items[node]
                    self._expanded.discard(descendant)
        for child in children:
            if child not in listed:
                self._add_folder(child, parent=item)
        item.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.DontShowIndicatorWhenChildless)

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
        for button in self._write_buttons:
            button.setEnabled(self._allow_change)
        if not self._allow_change:
            self._condition.setText("確定・解除や書き込みを試すには、「ガードと編集権」タブで保持中のガードを解放してください。")
        elif ancestor is not None and not own:
            self._condition.setText("このフォルダは親の確定で読み取り専用です。解除する場合は確定元を選択してください。")
        else:
            self._condition.setText("")

    def refresh(self):
        # 展開済みの場所に後から加わったフォルダも表示する。
        for item, path in tuple(self._items.items()):
            if item in self._items and path in self._expanded:
                self._discover_children(item, path)

        # 編集権の記録と確定状態を別々の列に出す。空欄は作業者の登録がないことを示す。
        self._ancestors.clear()
        for item, path in self._items.items():
            try:
                ancestor, editor = self._folders.status(path)
            except _OPERATION_ERRORS as error:
                item.setText(1, "確認不可")
                item.setToolTip(1, str(error))
                for column in range(2, 6):
                    item.setText(column, "")
                continue
            self._ancestors[path] = ancestor
            label = "読み取り専用" if ancestor is not None else "作業者あり" if editor is not None else "書き込み可"
            item.setText(1, label)
            item.setToolTip(1, "")
            item.setText(2, self._folders.display_path(ancestor) if ancestor is not None else "")
            item.setText(3, editor.user if editor is not None else "")
            item.setText(4, editor.host if editor is not None else "")
            item.setText(5, editor.started_at if editor is not None else "")
            item.setForeground(1, QColor("#8c3913") if ancestor is not None else self.palette().text())
        self._update_actions()

    def _attempt(self, action: str, operation: Callable[[Path], str]):
        directory = self._selected_path()
        if directory is None:
            return
        name = self._folders.display_path(directory)
        try:
            detail = operation(directory)
        except (StorageFinalizedError, EditConflictError) as error:
            self._events.appendPlainText(f"{action}を拒否｜{name}\n{error}")
        except _OPERATION_ERRORS as error:
            self._events.appendPlainText(f"{action}に失敗｜{name}\n{error}")
        else:
            self._events.appendPlainText(f"{action}に成功｜{detail}")
        self.refresh()

    def _change(self, *, finalized: bool):
        def apply(directory: Path) -> str:
            self._folders.change_finalization(directory, finalized=finalized)
            return self._folders.display_path(directory)

        self._attempt("確定" if finalized else "解除", apply)

    def _result(self, directory: Path, revision: int) -> str:
        return f"{self._folders.display_path(directory / '結果.json')}（更新回数 {revision}）"
