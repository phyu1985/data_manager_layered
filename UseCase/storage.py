""" データ保存先の設定・移行と、利用開始・終了時のガード清掃をまとめる。
"""
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path

from DataManager import LockCleanupReport as LockCleanupReport, Storage
from DataManager.storage import EditConflictError as EditConflictError, EditRevokedError as EditRevokedError, EditorInfo


def configure_storage(
    directory: Path,
    *,
    upgrade: bool = False,
    control_directory: Path | None = None,
) -> Path:
    """ 保存先を設定し、既存の親領域を使う場合も実際の保存ルートを返す。
    """
    if control_directory is not None:
        return Storage.initialize(directory, control_directory=control_directory).root

    storage = Storage.upgrade(directory) if upgrade else Storage.select(directory)
    return storage.root


def find_storage_root(directory: Path) -> Path | None:
    storage = Storage.find(directory)
    return storage.root if storage is not None else None


def storage_editor(directory: Path) -> EditorInfo | None:
    return Storage.discover(directory).editor(directory)


def cleanup_storage(directory: Path) -> LockCleanupReport:
    """ 既存の保存領域を見つけ、安全に清掃できた対象と残存理由を返す。
    """
    return Storage.discover(directory).cleanup_guards()


@contextmanager
def storage_session(
    storage: Storage,
    *,
    on_cleanup: Callable[[str, LockCleanupReport], None] | None = None,
) -> Generator[Storage, None, None]:
    """ 保存領域の利用開始時と終了時に清掃し、失敗した本処理も終了時の確認を通す。
    """
    started = storage.cleanup_guards()
    try:
        if on_cleanup is not None:
            on_cleanup("startup", started)
        yield storage
    finally:
        finished = storage.cleanup_guards()
        if on_cleanup is not None:
            on_cleanup("shutdown", finished)
