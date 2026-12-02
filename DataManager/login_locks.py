""" 同じ利用者のログインを共有ロックで排他し、監視用の取得記録を提供する。
"""
from collections.abc import Generator
from contextlib import ExitStack, contextmanager
from hashlib import sha256
from pathlib import Path
from typing import Literal

import portalocker
from portalocker.exceptions import AlreadyLocked
from pydantic import BaseModel, ConfigDict

from DataManager.file_io import LockInfo, read_lock_info, temporary_lock
from DataManager.read_only_inputs import guard_path_change


class LoginConflictError(RuntimeError):
    """ 同じ利用者のログインが共有上でロックを保持している。
    """


class LoginObservation(BaseModel):
    """ 一覧表示用のロック状態と、取得できた範囲の調査情報。
    """

    model_config = ConfigDict(frozen=True)

    path: Path
    state: Literal["active", "residual", "unknown"]
    user_id: str | None = None
    info: LockInfo | None = None
    detail: str = ""


def _login_filename(user_id: str) -> str:
    return sha256(user_id.encode("utf-8")).hexdigest() + ".lock"


@contextmanager
def hold_login_lock(accounts_directory: Path, user_id: str) -> Generator[None, None, None]:
    """ 同じ利用者IDの排他を取得し、ログアウト時に記録を片付ける。
    """
    directory = accounts_directory / "login_locks"
    with guard_path_change(directory), ExitStack() as stack:
        directory.mkdir(exist_ok=True)
        # OS上の利用者名とアプリの利用者IDは別項目。IDは調査用の対象として記録する。
        lock = temporary_lock(
            directory / _login_filename(user_id), timeout_seconds=0, resources=(user_id,), purpose="login",
        )
        # 取得の競合だけを二重ログインにする。呼出側の処理で起きた例外は、そのまま返す。
        try:
            stack.enter_context(lock)
        except AlreadyLocked:
            raise LoginConflictError("このユーザーはすでにログイン中です") from None
        yield


def observe_login_locks(accounts_directory: Path) -> tuple[LoginObservation, ...]:
    """ 既存のログインファイルを確認する。ログインや清掃は行わない。
    """
    try:
        return observe_login_locks_in(accounts_directory / "login_locks")
    except FileNotFoundError:
        # まだ一度もログインしていない共有先ではlogin_locksが未作成のことがある。
        accounts_directory.stat()
        return ()


def observe_login_locks_in(directory: Path) -> tuple[LoginObservation, ...]:
    """ 指定フォルダ直下のログインファイルを確認する。
    """
    # 直接指定したパスが消えた場合は、空の一覧として扱わず画面へエラーを返す。
    paths = tuple(sorted(path for path in directory.iterdir() if path.suffix == ".lock"))
    observed: list[LoginObservation] = []
    for path in paths:
        info = read_lock_info(path)
        user_id = None
        if info is not None:
            if info.purpose != "login" or len(info.resources) != 1 or _login_filename(info.resources[0]) != path.name:
                info = None
            else:
                user_id = info.resources[0]

        # rbで既存のファイルだけを開く。短い非待機の共有ロックを試し、取得できればすぐ返す。
        try:
            with portalocker.Lock(
                str(path), mode="rb", timeout=0, fail_when_locked=True,
                flags=portalocker.LOCK_SH | portalocker.LOCK_NB, raise_on_release_error=True,
            ):
                pass
        except AlreadyLocked:
            observed.append(LoginObservation(path=path, state="active", user_id=user_id, info=info))
        except FileNotFoundError:
            # 一覧の読取り中にログアウトした場合は、次の再読に任せる。
            continue
        except (OSError, portalocker.exceptions.LockException) as error:
            observed.append(LoginObservation(path=path, state="unknown", user_id=user_id, info=info, detail=str(error)))
        else:
            observed.append(LoginObservation(path=path, state="residual", user_id=user_id, info=info))
    return tuple(observed)
