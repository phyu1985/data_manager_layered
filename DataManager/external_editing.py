""" 外部エディタ用の平文を一時管理し、検証した内容だけを元ファイルへ反映する。
"""
from __future__ import annotations

from collections.abc import Callable, Generator
from contextlib import ExitStack, contextmanager
import hashlib
import os
from pathlib import Path
import stat
from tempfile import TemporaryDirectory, gettempdir
from typing import Generic, TypeVar

from DataManager.encryption import FileProtection
from DataManager.errors import ConfigurationError, SerializationError
from DataManager.file_io import CommitGuard, lock_file, write_file_atomically
from DataManager.read_only_inputs import guard_path_change
from DataManager.storage import EditHandle, Storage

Value = TypeVar("Value", covariant=True)
EditResult = TypeVar("EditResult")


class ExternalEditConflictError(SerializationError):
    """ 編集開始後に元ファイルが変わり、上書きを中止したことを示す。
    """


def _read_plaintext(target: Path, protection: FileProtection, password: str | None, timeout: float) -> tuple[bytes, bytes]:
    """ 読取ロック中に原本の内容を取得し、同じスナップショットを復号する。
    """
    with lock_file(target, timeout_seconds=timeout, read_only=True):
        original = target.read_bytes()

    return original, protection.decrypt(original, password)


@contextmanager
def _working_copy(
    name: str,
    content: bytes,
    temporary_directory: Path | None,
    *,
    read_only: bool = False,
) -> Generator[Path, None, None]:
    """ エディタへ渡す平文をセッションごとに分離し、終了時に削除する。
    """
    storage = Storage.find(temporary_directory) if temporary_directory is not None else None
    # 指定された一時置き場も保存領域内なら、コピーの作成から片付けまで確定を待たせる。
    with ExitStack() as scope:
        scope.enter_context(guard_path_change(temporary_directory if temporary_directory is not None else Path(gettempdir())))
        if storage is not None and temporary_directory is not None:
            scope.enter_context(storage.write_guard(temporary_directory))
        temporary = scope.enter_context(TemporaryDirectory(prefix="data-manager-edit-", dir=temporary_directory))
        path = Path(temporary) / name
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(content)

        if read_only:
            path.chmod(stat.S_IRUSR)
        yield path


@contextmanager
def view_plaintext(
    target: Path,
    *,
    encrypted: bool = False,
    password: str | None = None,
    temporary_directory: Path | None = None,
    lock_timeout_seconds: float = 10,
) -> Generator[Path, None, None]:
    """ 編集権を取らず、読取専用の一時コピーを参照期間だけ公開する。
    """
    target = target.resolve()
    protection = FileProtection(encrypted=encrypted)
    protection.check_password(password)
    _, plaintext = _read_plaintext(target, protection, password, lock_timeout_seconds)
    with _working_copy(target.name, plaintext, temporary_directory, read_only=True) as path:
        yield path


class PlaintextEdit(Generic[Value]):
    """ 一回の外部編集を管理する。エディタ起動と業務の検証規則は外から渡す。

    原文のbytesを保ち、モデルへの変換は検証だけに使う。保存し直すためのdumpは行わない。
    """

    def __init__(self,
        target: Path,
        working_path: Path,
        original: bytes,
        *,
        protection: FileProtection,
        password: str | None,
        validate: Callable[[bytes], Value],
        commit_guard: CommitGuard | None,
        handle: EditHandle | None,
        lock_timeout_seconds: float,
    ):
        """ 原本の照合値と今回の編集に必要な処理を、一つの寿命で保持する。
        """
        self._target = target
        self._working_path = working_path
        self._original_hash = hashlib.sha256(original).digest()
        self._protection = protection
        self._password = password
        self._validate = validate
        self._commit_guard = commit_guard
        self._handle = handle
        self._lock_timeout_seconds = lock_timeout_seconds
        self._closed = False
        self._applied = False

    @staticmethod
    @contextmanager
    def open(
        target: Path,
        *,
        encrypted: bool,
        password: str | None,
        validate: Callable[[bytes], EditResult],
        commit_guard: CommitGuard | None = None,
        temporary_directory: Path | None = None,
        lock_timeout_seconds: float = 10,
        force: bool = False,
    ) -> Generator[PlaintextEdit[EditResult], None, None]:
        """ 編集権と平文コピーを確保し、applyでのみ原本を更新する。
        """
        target = target.resolve()
        protection = FileProtection(encrypted=encrypted)
        protection.check_password(password)

        with ExitStack() as scope:
            storage = Storage.discover(target.parent) if force and commit_guard is None else Storage.find(target.parent)
            # 呼出側に編集権がある場合はそのガードを使い、二重取得を避ける。
            handle = None
            if commit_guard is not None:
                if force:
                    raise ConfigurationError("commit_guardを指定した編集ではforceを使えません")
            elif storage is not None:
                handle = scope.enter_context(storage.edit(target.parent, force=force))
                commit_guard = handle.commit_guard

            # 別の編集権が渡された場合も、確定済みの原本については編集用コピーを作らない。
            # 読込みとコピー中だけ保護し、applyでは保存用ガードで再確認する。
            with storage.write_guard(target) if storage is not None else guard_path_change(target):
                original, plaintext = _read_plaintext(target, protection, password, lock_timeout_seconds)
                working_path = scope.enter_context(_working_copy(target.name, plaintext, temporary_directory))

            # 共有の編集権はwith終了まで維持する。
            # 検証関数の戻り値から編集結果の型を決め、実行時に型引数の指定を求めない。
            editing = PlaintextEdit(
                target,
                working_path,
                original,
                protection=protection,
                password=password,
                validate=validate,
                commit_guard=commit_guard,
                handle=handle,
                lock_timeout_seconds=lock_timeout_seconds,
            )
            try:
                editing._check_open()
                yield editing
            finally:
                editing._closed = True
                editing._password = None

    @property
    def path(self) -> Path:
        """ エディタへ渡す一時ファイル。パスワードや元ファイルの保存操作は公開しない。
        """
        self._check_open()
        return self._working_path

    def _check_open(self):
        """ 終了後の再保存や、一時パスの再利用を拒否する。
        """
        if self._closed or self._applied:
            raise RuntimeError("この外部編集は終了しています")
        if self._handle is not None:
            self._handle.check()

    def apply(self) -> Value:
        """ 一度読み取った平文を検証・暗号化し、元ファイルの変更がなければ確定する。
        """
        self._check_open()
        if self._working_path.is_symlink() or not self._working_path.is_file():
            raise SerializationError("編集用ファイルが削除または置換されています")

        # 1. エディタで保存された内容を一度だけ読む。この同じbytesを検証と保存へ使う。
        content = self._working_path.read_bytes()

        # 2. 形式・モデルに応じて検証する。失敗時は一時ファイルから再編集できる。
        value = self._validate(content)

        # 3. 検証済みの原文を暗号化する。valueをdumpし直さないため、改行や列順を保てる。
        protected = self._protection.encrypt(content, self._password)

        # 4. 原本が編集開始後に変わっていないか、ファイルロック内で照合する。
        # 共有編集の規約を通らないツールからの変更も、内容のハッシュで検出する。
        with lock_file(self._target, timeout_seconds=self._lock_timeout_seconds):
            try:
                current_hash = hashlib.sha256(self._target.read_bytes()).digest()
            except FileNotFoundError as error:
                raise ExternalEditConflictError("編集中に元ファイルが削除されました。読み直してください") from error
            if current_hash != self._original_hash:
                raise ExternalEditConflictError("編集中に元ファイルが変更されました。読み直してください")

            # 5. 暗号文の一時ファイルを完成させ、commit_guardで編集権を再確認して原本を置換する。
            write_file_atomically(self._target, protected, commit_guard=self._commit_guard)

        # 保存は一回で完了。一時ファイルの削除と編集権の解放は、呼出元のwith終了時に行う。
        self._applied = True
        return value
