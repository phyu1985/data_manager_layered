""" 保存領域とログインの監視画面が使う操作をまとめる。
"""
from pathlib import Path

from DataManager.login_locks import observe_login_locks as observe_login_locks
from DataManager.login_locks import observe_login_locks_in as observe_login_locks_in
from DataManager.storage import EditorInfo as EditorInfo, Storage


class StorageFolders:
    """ 一つの保存領域について、確定状態と登録されている作業者を表示する窓口。
    """

    def __init__(self, storage: Storage, *, root_name: str | None = None):
        self._storage = storage
        self._root_name = root_name or storage.root.name or str(storage.root)

    @classmethod
    def open(cls, root: Path) -> "StorageFolders":
        return cls(Storage(root))

    @property
    def root(self) -> Path:
        return self._storage.root

    def display_path(self, path: Path) -> str:
        return "/".join((self._root_name, *path.relative_to(self.root).parts))

    def children(self, directory: Path) -> tuple[Path, ...]:
        # 展開した階層だけを読む。管理フォルダと、別領域へ出られるリンクは一覧から除く。
        return tuple(
            path for path in sorted(directory.iterdir(), key=lambda child: child.name.casefold())
            if path != self._storage.control_directory and not path.is_symlink()
            and not path.is_junction() and path.is_dir()
        )

    def status(self, directory: Path) -> tuple[Path | None, EditorInfo | None]:
        return self._storage.observe_folder(directory)

    def change_finalization(self, directory: Path, *, finalized: bool):
        if finalized:
            self._storage.finalize(directory)
        else:
            self._storage.unfinalize(directory)
