""" 同じ利用者で動くアプリ同士のログインを、共有ファイルのOSロックで排他する。
"""
from collections.abc import Generator
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path

import portalocker
from portalocker.exceptions import AlreadyLocked


_WINDOWS_SHARING_VIOLATION = 32


class LoginConflictError(RuntimeError):
    """ 同じ利用者のログインが共有上でロックを保持している。
    """


@contextmanager
def hold_login_lock(accounts_directory: Path, user_id: str) -> Generator[None, None, None]:
    """ 同じ利用者IDの排他を即時に取得し、ログアウト時に解除してファイルを片付ける。
    """
    directory = accounts_directory / "login_locks"
    directory.mkdir(exist_ok=True)
    key = sha256(user_id.encode("utf-8")).hexdigest()

    # ファイルの取得と削除の順序はportalockerに任せる。POSIXでは取得時に
    # 開いたファイルが現在のパスと一致するか確認し、削除済みのファイルでの取得を防ぐ。
    lock = portalocker.TemporaryFileLock(
        str(directory / f"{key}.lock"),
        timeout=0,
        flags=portalocker.LOCK_EX | portalocker.LOCK_NB,
        raise_on_release_error=True,
    )

    # 取得時の競合だけを二重ログインとして扱う。取得できなければ終了処理は行わない。
    try:
        lock.acquire()
    except AlreadyLocked:
        raise LoginConflictError("このユーザーはすでにログイン中です") from None

    try:
        yield
    finally:
        try:
            lock.release()
        except PermissionError as error:
            # Windowsではロックを解放してファイルを閉じた後に削除する。その間に
            # 別のログインが開いた場合は削除を見送り、そのログインの終了時に片付ける。
            # 書き込み権限の不足など、共有モードの違反以外は呼び出し元へ返す。
            if getattr(error, "winerror", None) != _WINDOWS_SHARING_VIOLATION:
                raise
