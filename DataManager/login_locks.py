""" 同じ利用者で動くアプリ同士のログインを、共有ファイルのOSロックで排他する。
"""
from collections.abc import Generator
from contextlib import ExitStack, contextmanager
from hashlib import sha256
from pathlib import Path

import portalocker
from portalocker.exceptions import AlreadyLocked


class LoginConflictError(RuntimeError):
    """ 同じ利用者のログインが共有上でロックを保持している。
    """


@contextmanager
def hold_login_lock(accounts_directory: Path, user_id: str) -> Generator[None, None, None]:
    """ 同じ利用者IDの排他を即時に取得し、ログアウトまで保持する。
    """
    # 共有内の固定名を使う。ロックの解除後も同じファイルを残し、別ファイルへの排他の分裂を防ぐ。
    directory = accounts_directory / "login_locks"
    directory.mkdir(exist_ok=True)
    key = sha256(user_id.encode("utf-8")).hexdigest()
    lock = portalocker.Lock(
        str(directory / f"{key}.lock"),
        mode="a+b",
        timeout=0,
        flags=portalocker.LOCK_EX | portalocker.LOCK_NB,
        raise_on_release_error=True,
    )

    # 取得時の競合だけを二重ログインとして扱う。共有への接続や権限のエラーは呼出側へ返す。
    with ExitStack() as stack:
        try:
            stack.enter_context(lock)
        except AlreadyLocked:
            raise LoginConflictError("このユーザーはすでにログイン中です") from None

        yield
