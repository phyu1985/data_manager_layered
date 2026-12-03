""" 協調するプロセス間の排他と、ファイル単位の保存。

保存領域内は管理場所を共有し、排他用ファイルは解放時に削除する。ロック不能時のフォールバックは行わない。
全件保存と直接追記の保証は異なる。追記の途中でのI/O障害は復旧の対象になる。
"""
from __future__ import annotations

from collections.abc import Callable, Generator, Sequence
from contextlib import AbstractContextManager, ExitStack, contextmanager, nullcontext, suppress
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
from DataManager.read_only_inputs import ReadOnlyInputError, guard_path_change, read_only_input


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


def _lock_info_path(path: Path) -> Path:
    return path.with_name(path.name + ".info.json")


def read_lock_info(path: Path) -> LockInfo | None:
    """ 診断用の取得記録を読む。読めなくても元のロック失敗を維持する。
    """
    for candidate in (_lock_info_path(path), path):
        try:
            return LockInfo.model_validate_json(candidate.read_bytes())
        except (OSError, ValueError):
            continue
    return None


def _permission_failure(error: PermissionError, operation: str) -> PermissionError:
    """ OSの情報を残したまま、失敗した処理の段階を付ける。
    """
    winerror = getattr(error, "winerror", None)
    reason = (
        "共有制限（OSから保持元は特定できません）" if winerror in {32, 33}
        else "アクセス拒否（権限やファイルの共有状態を確認してください）"
    )
    message = f"{operation} / {reason} / OSの詳細={error.strerror or str(error)}"
    return PermissionError(error.errno, message, error.filename, winerror, error.filename2)


def lock_failure(
    error: PermissionError | portalocker.exceptions.LockException,
    path: Path,
    *,
    resources: Sequence[str],
    purpose: str,
    recorded: bool,
) -> Exception:
    """ 要求と取得記録を並べ、競合とアクセス拒否を区別する。
    """
    request = f"操作={purpose} / 対象={', '.join(resources)} / ロック先={path}"
    if isinstance(error, PermissionError):
        # OSが共有違反を報告した場合は、ガードの取得記録も確認する。
        if recorded and getattr(error, "winerror", None) in {32, 33}:
            info = read_lock_info(path)
            request = f"{request} / {_describe_holder(info)}"
        return _permission_failure(error, f"ロック取得失敗。{request}")
    if not isinstance(error, portalocker.exceptions.AlreadyLocked):
        return portalocker.exceptions.LockException(f"ロック取得失敗。{request} / OSの詳細={error}", fh=error.fh)

    # JSONは異常終了後にも残り得る。競合の判定はOSの結果を使い、記録は調査に使う。
    info = read_lock_info(path) if recorded else None
    holder = _describe_holder(info, error.holder_pid)
    return portalocker.exceptions.AlreadyLocked(
        f"ロック競合。{request} / {holder} / OSの詳細={error}",
        fh=error.fh,
        holder_pid=error.holder_pid,
    )


def _describe_holder(info: LockInfo | None, holder_pid: int | None = None) -> str:
    if info is not None:
        return (
            f"直近の取得記録=操作 {info.purpose}、対象 {', '.join(info.resources)}、"
            f"{info.user}@{info.host} (PID {info.process_id})、取得時刻 {info.acquired_at.isoformat()}"
        )
    if holder_pid is not None:
        return f"OS報告の保持プロセス=PID {holder_pid}"
    return "取得者情報は確認できません"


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
        try:
            with guard_path_change(path), guard_path_change(_lock_info_path(path)):
                deleted, issue = _cleanup_lock_file(path)
        except ReadOnlyInputError as error:
            remaining.append(LockCleanupIssue(path=path, kind="unsafe", reason=str(error)))
            continue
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
            # 非待機で取得できたガードと対になる診断記録だけを片付ける。
            with suppress(OSError):
                _lock_info_path(path).unlink(missing_ok=True)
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
        detail = lock_failure(error, path, resources=(str(path),), purpose="cleanup", recorded=True)
        return False, LockCleanupIssue(path=path, kind="busy", reason=str(detail))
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


def resolve_file_path(base_directory: Path, path: str | Path) -> Path:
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
    # .lockと診断用JSONをどちらも変更できることを確認してから、ファイルの作成に進む。
    with guard_path_change(path), guard_path_change(_lock_info_path(path)):
        # 取得失敗時に他者のガードを消さず、待機中に削除・再作成された対象も再確認する。
        lock = portalocker.TemporaryFileLock(
            str(path),
            timeout=timeout_seconds,
            fail_when_locked=False,
            flags=portalocker.LOCK_EX | portalocker.LOCK_NB,
            raise_on_release_error=True,
        )
        try:
            stream = cast(TextIOWrapper, lock.acquire())
        except (PermissionError, portalocker.exceptions.LockException) as error:
            raise lock_failure(error, path, resources=resources, purpose=purpose, recorded=True) from error

        diagnostic = _lock_info_path(path)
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
            payload = info.model_dump_json(indent=2) + "\n"
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())

            # 排他中に別ハンドルから.lockを読めない場合に備え、同じ内容を診断用に公開する。
            with suppress(OSError):
                write_file_atomically(diagnostic, payload.encode("utf-8"))
            yield info
        finally:
            # 次の取得者の記録を消さないよう、自分のロックを解放する前に片付ける。
            with suppress(OSError):
                diagnostic.unlink(missing_ok=True)
            try:
                lock.release()
            except PermissionError as error:
                # Windowsで他の待機者・取得者が開いていれば、最後に閉じる処理へ削除を委ねる。
                # 権限不足などの削除失敗は隠さず、共有違反だけを通常の引継ぎとして扱う。
                if os.name != "nt" or error.winerror != 32:
                    raise _permission_failure(error, f"ガードの解放に失敗。ロック先={path}") from error


@contextmanager
def lock_data_file(
    path: Path,
    *,
    timeout_seconds: float,
    mode: Literal["rb", "ab"],
) -> Generator[BinaryIO, None, None]:
    """ データ本体をロックし、取得時の競合と本体I/Oの失敗を分ける。
    """
    exclusive = mode == "ab"
    purpose = "append" if exclusive else "read"
    lock = portalocker.Lock(
        str(path),
        mode=mode,
        timeout=timeout_seconds,
        flags=(portalocker.LOCK_EX if exclusive else portalocker.LOCK_SH) | portalocker.LOCK_NB,
        raise_on_release_error=True,
    )
    with guard_path_change(path) if exclusive else nullcontext():
        with ExitStack() as stack:
            try:
                stream = cast(BinaryIO, stack.enter_context(lock))
            except (PermissionError, portalocker.exceptions.LockException) as error:
                raise lock_failure(error, path, resources=(str(path),), purpose=purpose, recorded=False) from error
            yield stream


@contextmanager
def lock_file(
    path: Path,
    *,
    timeout_seconds: float,
    read_only: bool = False,
    purpose: str = "save",
) -> Generator[None, None, None]:
    """ Repositoryの入出力で、参照専用登録と保存領域に応じた排他経路を選ぶ。

    register_path_read_onlyでメモリへ登録した入力は、read_only_inputで検出する。
    登録先の読込ではデータ本体だけを共有ロックし、.lockや診断JSONは作らない。
    書込みではguard_path_changeが同じ登録を照合し、該当するパスへの変更を拒否する。
    """
    validate_lock_timeout(timeout_seconds)

    # メモリの参照専用登録を先に調べる。登録済みなら、親にStorageがあっても管理領域を使わず、
    # データ本体をrbで開いてOSの共有ロックを取る。登録だけでは読込の排他まで行っていない。
    if read_only and read_only_input(path) is not None:
        with lock_data_file(path, timeout_seconds=timeout_seconds, mode="rb"):
            yield
        return

    with nullcontext() if read_only else guard_path_change(path):
        with _lock_file(path, timeout_seconds=timeout_seconds, read_only=read_only, purpose=purpose):
            yield


@contextmanager
def _lock_file(path: Path, *, timeout_seconds: float, read_only: bool, purpose: str) -> Generator[None, None, None]:
    from DataManager.storage import Storage

    storage = Storage.find(path.parent)
    if storage is not None:
        # 保存先の親の作成から実際の書込みまでを、確定の切替と同じガードで保護する。
        with storage.file_guard(path, timeout_seconds, purpose="read" if read_only else purpose, read_only=read_only):
            if not read_only:
                _create_parent(path)
            yield
        return

    if read_only:
        # 単独の入力は実ファイルを共有ロックする。存在しない親も作成しない。
        # JSONLの直接追記側も実ファイルを排他ロックし、途中のレコードを読ませない。
        with lock_data_file(path, timeout_seconds=timeout_seconds, mode="rb"):
            yield
        return

    # 単独保存は処理中だけ隣にガードを置き、隠し管理フォルダを増やさない。
    _create_parent(path)
    with temporary_lock(
        path.with_name(path.name + ".lock"),
        timeout_seconds=timeout_seconds,
        resources=(str(path.resolve()),),
        purpose=purpose,
    ):
        yield


def _create_parent(path: Path):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except PermissionError as error:
        raise _permission_failure(error, f"保存先のフォルダを準備できません。保存先={path}") from error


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
    with guard_path_change(path):
        # 置換が同じファイルシステム内で行われるよう、保存先と同じディレクトリへ作る。
        try:
            file_descriptor, temporary_file_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
        except PermissionError as error:
            raise _permission_failure(error, f"保存用の一時ファイルを作れません。保存先={path}") from error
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
            # 呼出側から渡されたcommit_guardは、ここで保存先pathを渡して初めて呼ぶ。
            # 一時ファイルへ書き出した後に編集権を確認し、os.replaceが戻るまで同じガードを保持する。
            with commit_guard(path) if commit_guard is not None else nullcontext():
                # Windowsの一時的な共有制限は、排他範囲を保ったまま短時間だけ再試行する。
                for attempt in range(6):
                    try:
                        os.replace(temporary_file_path, path)
                        break
                    except PermissionError as error:
                        if os.name != "nt" or error.winerror not in {5, 32} or attempt == 5:
                            raise _permission_failure(error, f"データ本体の置換に失敗。保存先={path}") from error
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
