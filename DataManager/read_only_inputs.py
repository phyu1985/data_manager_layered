""" 参照用に登録した入力フォルダへの変更を、同じアプリ内で防ぐ。
"""
from collections import Counter
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from threading import Lock


class ReadOnlyInputError(PermissionError):
    """ 参照用として登録された入力フォルダへの変更を拒否する。
    """


_inputs: set[Path] = set()
_writes: Counter[tuple[Path, bool]] = Counter()
_lock = Lock()


def register_read_only_input(directory: Path):
    """ 既存フォルダとその配下を、アプリ終了まで参照用として扱う。
    """
    directory = directory.resolve()
    if not directory.is_dir():
        raise NotADirectoryError(f"参照用の入力フォルダがありません: {directory}")

    # 書き込みが完了してから登録できるようにする。判定と登録だけを排他し、別々の保存は並行できる。
    with _lock:
        for path, include_descendants in _writes:
            if path.is_relative_to(directory) or (include_descendants and directory.is_relative_to(path)):
                raise ReadOnlyInputError(f"編集中または書込み中のため参照用に登録できません。対象={path} / 入力フォルダ={directory}")
        _inputs.add(directory)


def read_only_input(path: Path) -> Path | None:
    """ 対象パスを含む、最も近い参照用の入力フォルダを返す。
    """
    path = path.resolve()
    with _lock:
        return next((parent for parent in (path, *path.parents) if parent in _inputs), None)


@contextmanager
def guard_path_change(path: Path, *, include_descendants: bool = False) -> Generator[None, None, None]:
    """ 作成や変更の前に保護範囲を確認し、操作中の参照用登録を止める。
    """
    path = path.resolve()
    operation = (path, include_descendants)
    with _lock:
        source = next((parent for parent in (path, *path.parents) if parent in _inputs), None)
        if source is None and include_descendants:
            source = next((directory for directory in sorted(_inputs) if directory.is_relative_to(path)), None)
        if source is not None:
            raise ReadOnlyInputError(f"参照用の入力フォルダは変更できません。対象={path} / 入力フォルダ={source}")
        _writes[operation] += 1

    try:
        yield
    finally:
        with _lock:
            _writes[operation] -= 1
            if _writes[operation] == 0:
                del _writes[operation]
