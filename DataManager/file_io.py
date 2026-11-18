""" 協調するプロセス間の排他と、ファイル単位の保存。

保存領域内は管理場所を共有し、排他用ファイルは解放時に削除する。ロック不能時のフォールバックは行わない。
全件保存と直接追記の保証は異なる。追記の途中でのI/O障害は復旧の対象になる。
"""
from __future__ import annotations

from collections.abc import Callable, Generator, Sequence
from contextlib import AbstractContextManager, ExitStack, contextmanager, nullcontext
from datetime import datetime, timezone
import getpass
from io import TextIOWrapper
from math import isfinite
import os
from pathlib import Path
import socket
import stat
import tempfile
import time
from typing import BinaryIO, Literal, cast
from uuid import uuid4

import portalocker
from pydantic import BaseModel, ConfigDict, Field

from DataManager.errors import ConfigurationError


class LockInfo(BaseModel):
    """ 最後にロックを取得した処理の調査用情報。排他や失効の判断には使わない。
    """

    model_config = ConfigDict(frozen=True)

    acquired_at: datetime
    user: str
    host: str
    process_id: int
    lock_id: str
    resources: tuple[str, ...] = Field(min_length=1)
    purpose: str


class LockCleanupIssue(BaseModel):
    """ 清掃後も残した対象と理由。使用中・失敗・対象外を呼出元へ返す。
    """

    model_config = ConfigDict(frozen=True)

    path: Path
    kind: Literal["busy", "error", "unsafe"]
    reason: str


class LockCleanupReport(BaseModel):
    """ 清掃で削除したガードと、保護・通知する対象をまとめる。
    """

    model_config = ConfigDict(frozen=True)

    removed: tuple[Path, ...] = ()
    remaining: tuple[LockCleanupIssue, ...] = ()


def cleanup_lock_files(paths: Sequence[Path]) -> LockCleanupReport:
    """ 明示された既存ガードだけを清掃する。データの走査やPIDによる判定は行わない。
    """
    # 候補ごとに清掃結果を集め、使用中・対象外・削除失敗を残った理由として返す。
    removed: list[Path] = []
    remaining: list[LockCleanupIssue] = []
    for path in dict.fromkeys(paths):
        deleted, issue = _cleanup_lock_file(path)
        if deleted:
            removed.append(path.absolute())
        if issue is not None:
            remaining.append(issue)
    return LockCleanupReport(removed=tuple(removed), remaining=tuple(remaining))


def _cleanup_lock_file(path: Path) -> tuple[bool, LockCleanupIssue | None]:
    """ 記録を保存したまま非待機で取得し、協調する取得者と対象を分裂させずに削除する。
    """
    try:
        path = path.absolute()
        if path.suffix != ".lock":
            return False, LockCleanupIssue(path=path, kind="unsafe", reason=".lock以外は清掃しません")
        if not stat.S_ISREG(path.lstat().st_mode):
            return False, LockCleanupIssue(path=path, kind="unsafe", reason="通常ファイル以外は清掃しません")

        # r+bはファイルを新規作成・切詰めしない。使用中の取得者のJSONにも触れない。
        lock = portalocker.Lock(
            str(path),
            mode="r+b",
            timeout=0,
            fail_when_locked=True,
            flags=portalocker.LOCK_EX | portalocker.LOCK_NB,
            raise_on_release_error=True,
        )
        try:
            stream = lock.acquire()
            identity = os.fstat(stream.fileno())
            current = path.lstat()
            if not stat.S_ISREG(current.st_mode) or not os.path.samestat(identity, current):
                return False, LockCleanupIssue(path=path, kind="unsafe", reason="取得中に対象が差し替えられました")
            if os.name != "nt":
                # POSIXは保持中に削除する。通常の取得者はTemporaryFileLockで同一性を再確認する。
                path.unlink()
                return True, None
        finally:
            lock.release()

        # Windowsは閉じてから削除する。他の取得者・待機者が開いていれば削除できない。
        # 同じパスに別世代のガードができた場合も、今回の清掃では触れない。
        for attempt in range(4):
            current = path.lstat()
            if not stat.S_ISREG(current.st_mode) or not os.path.samestat(identity, current):
                return False, LockCleanupIssue(path=path, kind="unsafe", reason="解放後に対象が差し替えられました")
            try:
                path.unlink()
                return True, None
            except PermissionError as error:
                if error.winerror not in {5, 32} or attempt == 3:
                    raise
                time.sleep(0.05)
    except FileNotFoundError:
        return False, None
    except portalocker.exceptions.AlreadyLocked as error:
        return False, LockCleanupIssue(path=path, kind="busy", reason=str(error))
    except portalocker.exceptions.LockException as error:
        return False, LockCleanupIssue(path=path, kind="error", reason=str(error))
    except OSError as error:
        kind = "busy" if isinstance(error, PermissionError) and getattr(error, "winerror", None) == 32 else "error"
        return False, LockCleanupIssue(path=path, kind=kind, reason=str(error))
    return False, None


CommitGuard = Callable[[Path], AbstractContextManager[None]]


def validate_lock_timeout(timeout_seconds: float):
    """ 待機時間が有限の非負数であることを確認する。
    """
    if not isfinite(timeout_seconds) or timeout_seconds < 0:
        raise ConfigurationError("lock_timeout_secondsは有限の0以上の値を指定してください")


def resolve_file_path(
    base_directory: Path,
    path: str | Path,
) -> Path:
    """ 入力パスを実際の保存先へ揃え、パス表記の違いでロックが分かれるのを防ぐ。
    """
    candidate_path = Path(path)

    # 絶対パスは呼び出し元の指定を使い、相対パスだけ基準ディレクトリに結び付ける。
    if not candidate_path.is_absolute():
        candidate_path = base_directory / candidate_path

    # パス表記の違いだけでガードが分かれないよう、実際の保存先へ揃える。
    return candidate_path.resolve()


@contextmanager
def temporary_lock(
    path: Path,
    *,
    timeout_seconds: float,
    resources: Sequence[str],
    purpose: str,
) -> Generator[LockInfo, None, None]:
    """ 取得者の情報をガードへ記録し、待機者との競合と解放時の削除を管理する。
    """
    validate_lock_timeout(timeout_seconds)
    # 取得失敗時に他者のガードを消さず、待機中に削除・再作成された対象も再確認する。
    lock = portalocker.TemporaryFileLock(
        str(path),
        timeout=timeout_seconds,
        fail_when_locked=False,
        flags=portalocker.LOCK_EX | portalocker.LOCK_NB,
        raise_on_release_error=True,
    )
    stream = cast(TextIOWrapper, lock.acquire())
    try:
        # 取得できた処理だけが記録を更新する。記録に失敗した場合もfinallyで解放する。
        info = LockInfo(
            acquired_at=datetime.now(timezone.utc),
            user=getpass.getuser(),
            host=socket.gethostname(),
            process_id=os.getpid(),
            lock_id=uuid4().hex,
            resources=tuple(sorted(set(resources))),
            purpose=purpose,
        )
        stream.reconfigure(encoding="utf-8", newline="\n")
        stream.seek(0)
        stream.truncate(0)
        stream.write(info.model_dump_json(indent=2) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
        yield info
    finally:
        try:
            lock.release()
        except PermissionError as error:
            # Windowsで他の待機者・取得者が開いていれば、最後に閉じる処理へ削除を委ねる。
            # 権限不足などの削除失敗は隠さず、共有違反だけを通常の引継ぎとして扱う。
            if os.name != "nt" or error.winerror != 32:
                raise


@contextmanager
def lock_file(
    path: Path,
    *,
    timeout_seconds: float,
    read_only: bool = False,
    purpose: str = "save",
) -> Generator[None, None, None]:
    """ 保存領域の排他を共有し、領域外の読取りでは入力側に管理ファイルを作らない。
    """
    validate_lock_timeout(timeout_seconds)
    from DataManager.storage import Storage

    storage = Storage.find(path.parent)
    if storage is not None:
        if not read_only:
            path.parent.mkdir(parents=True, exist_ok=True)
        with storage.file_guard(path, timeout_seconds, purpose="read" if read_only else purpose):
            yield
        return

    if read_only:
        # 単独の入力は実ファイルを共有ロックする。存在しない親も作成しない。
        # JSONLの直接追記側も実ファイルを排他ロックし、途中のレコードを読ませない。
        with portalocker.Lock(
            str(path),
            mode="rb",
            timeout=timeout_seconds,
            flags=portalocker.LOCK_SH | portalocker.LOCK_NB,
            raise_on_release_error=True,
        ):
            yield
        return

    # 単独保存は処理中だけ隣にガードを置き、隠し管理フォルダを増やさない。
    path.parent.mkdir(parents=True, exist_ok=True)
    with temporary_lock(
        path.with_name(path.name + ".lock"),
        timeout_seconds=timeout_seconds,
        resources=(str(path.resolve()),),
        purpose=purpose,
    ):
        yield


@contextmanager
def lock_directory(
    directory: Path,
    *,
    timeout_seconds: float = 0,
    force: bool = False,
) -> Generator[Path, None, None]:
    """ フォルダ単位の編集権の互換入口。保存時検証が必要ならStorage.editを使う。

    異常終了で残る所有者情報は自動破棄せず、force=Trueで明示的に引き継ぐ。
    """
    resolved_directory = directory.resolve()

    from DataManager.storage import EditConflictError, Storage

    validate_lock_timeout(timeout_seconds)
    storage = Storage.discover(resolved_directory)
    deadline = time.monotonic() + timeout_seconds

    # 編集権が取れなければ期限まで再試行し、取得した権利は呼出側のwithが終わるまで保持する。
    with ExitStack() as stack:
        while True:
            try:
                stack.enter_context(storage.edit(resolved_directory, force=force))
                break
            except EditConflictError:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise
                time.sleep(min(remaining, 0.1))
        yield resolved_directory


def write_file_atomically(
    path: Path,
    content: bytes | Callable[[BinaryIO], None],
    *,
    commit_guard: CommitGuard | None = None,
):
    """ バイト列または書込処理を一時ファイルへ適用し、保存先を原子的に置き換える。

    呼び出し元が必要なロックを保持すること。失敗時も一時ファイルを片付ける。
    """
    # 置換が同じファイルシステム内で行われるよう、保存先と同じディレクトリへ作る。
    file_descriptor, temporary_file_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    temporary_file_path = Path(temporary_file_name)

    try:
        # 保存先へ触れる前に、一時ファイルの内容を最後まで書き出して同期する。
        with os.fdopen(file_descriptor, "w+b") as stream:
            # HDF5などは一時ファイルへ直接書き、完成したファイル全体のbytes化を省く。
            if callable(content):
                content(stream)
            else:
                stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())

        # 内容を書き出して同期できた場合だけ切り替え、途中までの内容を保存先へ見せない。
        # 書出しを終えてから、編集権の確認と置換を同じ排他区間で行う。
        with commit_guard(path) if commit_guard is not None else nullcontext():
            # Windowsの一時的な共有制限は、排他範囲を保ったまま短時間だけ再試行する。
            for attempt in range(6):
                try:
                    os.replace(temporary_file_path, path)
                    break
                except PermissionError as error:
                    if os.name != "nt" or error.winerror not in {5, 32} or attempt == 5:
                        raise
                    time.sleep(0.05)
    finally:
        # 成功時は置換で元の一時パスが消え、失敗時だけ一時ファイルが残る。
        temporary_file_path.unlink(missing_ok=True)


def read_last_nonblank_line(stream: BinaryIO) -> tuple[bytes, int]:
    """ 末尾の非空行と、その開始位置を返す。

    戻り値の行は改行を含まない。JSONとしての妥当性は呼び出し元で検証する。
    """
    # ファイル末尾から一定量ずつ読み戻し、最後の非空行を探す。
    read_position = stream.seek(0, os.SEEK_END)
    trailing_content = b""

    while read_position:
        # 最初の行は途中から読んだ可能性があるため、確定した行だけを調べる。
        read_size = min(read_position, 8192)
        read_position -= read_size
        stream.seek(read_position)
        trailing_content = stream.read(read_size) + trailing_content

        # 開始位置をバイト数で追えるよう、改行を含めて後ろから行を調べる。
        lines = trailing_content.splitlines(keepends=True)
        line_end_offset = read_position + len(trailing_content)

        for line_index in range(len(lines) - 1, -1, -1):
            line = lines[line_index]
            line_start_offset = line_end_offset - len(line)
            is_complete_line = read_position == 0 or line_index > 0

            if line.strip() and is_complete_line:
                return line.rstrip(b"\r\n"), line_start_offset

            line_end_offset = line_start_offset

    raise ValueError("JSONLファイルに非空行がありません")
