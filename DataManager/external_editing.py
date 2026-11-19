""" 外部エディタ用の平文を一時管理し、検証した内容だけを元ファイルへ反映する。
"""
from __future__ import annotations

from collections.abc import Callable, Generator
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Generic, TypeVar

from DataManager.encryption import FileProtection
from DataManager.errors import SerializationError
from DataManager.file_io import CommitGuard, lock_file, write_file_atomically

Value = TypeVar("Value")


class ExternalEditConflictError(SerializationError):
    """ 編集開始後に元ファイルが変わり、上書きを中止したことを示す。
    """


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
        self._closed = False
        self._applied = False

    @classmethod
    @contextmanager
    def open(cls,
        target: Path,
        *,
        encrypted: bool,
        password: str | None,
        validate: Callable[[bytes], Value],
        commit_guard: CommitGuard | None = None,
        temporary_directory: Path | None = None,
    ) -> Generator[PlaintextEdit[Value], None, None]:
        """ 復号に成功してから編集用ファイルを作り、正常・取消・例外で片付ける。
        """
        # 1. 原本の暗号文と、編集開始時点の平文を取得する。原本自体は変更しない。
        # このファイルロックは読取中だけ保持し、エディタ操作の間は解放しておく。
        target = target.resolve()
        protection = FileProtection(encrypted=encrypted)
        with lock_file(target, timeout_seconds=10, read_only=True):
            original = target.read_bytes()
            plaintext = protection.decrypt(original, password)

        # 2. エディタで開ける実ファイルを作る。既定は端末の一時領域で、一編集ごとに分離する。
        # TemporaryDirectoryのwithを抜けると、中のCSVを含めて一時フォルダが削除される。
        with TemporaryDirectory(prefix="data-manager-edit-", dir=temporary_directory) as temporary:
            working_path = Path(temporary) / target.name
            descriptor = os.open(working_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(plaintext)

            # 3. 原本の比較情報・パスワード・検証処理を、今回の編集窓口へまとめる。
            # validateはAccountFilesから渡された関数で、編集後のapplyから呼び出す。
            editing = cls(
                target,
                working_path,
                original,
                protection=protection,
                password=password,
                validate=validate,
                commit_guard=commit_guard,
            )
            try:
                # 4. 準備した窓口を呼出側へ渡して待つ。保存はapplyを呼んだときだけ行う。
                # 呼出側のwithが正常終了・return・例外で終わると、下のfinallyへ進む。
                yield editing
            finally:
                # 5. 再利用を禁止してパスワードの参照を外し、外側のwithによる削除へ進む。
                # ここでの後始末は保存ではない。applyなしで終了しても、原本には触れない。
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

    def apply(self) -> Value:
        """ 一度読み取った平文を検証・暗号化し、元ファイルの変更がなければ確定する。
        """
        self._check_open()
        if self._working_path.is_symlink() or not self._working_path.is_file():
            raise SerializationError("編集用ファイルが削除または置換されています")

        # 1. エディタで保存された内容を一度だけ読む。この同じbytesを検証と保存へ使う。
        content = self._working_path.read_bytes()

        # 2. openで登録された検証を実行する。利用者一覧ならCSVの型とID重複を確認する。
        # 失敗するとここで止まるため、元ファイルは未変更で、一時CSVも再編集に使える。
        value = self._validate(content)

        # 3. 検証済みの原文を暗号化する。valueをdumpし直さないため、改行や列順を保てる。
        protected = self._protection.encrypt(content, self._password)

        # 4. 原本が編集開始後に変わっていないか、ファイルロック内で照合する。
        # 共有編集の規約を通らないツールからの変更も、内容のハッシュで検出する。
        with lock_file(self._target, timeout_seconds=10):
            current_hash = hashlib.sha256(self._target.read_bytes()).digest()
            if current_hash != self._original_hash:
                raise ExternalEditConflictError("編集中に元ファイルが変更されました。読み直してください")

            # 5. 暗号文の一時ファイルを完成させ、commit_guardで編集権を再確認して原本を置換する。
            write_file_atomically(self._target, protected, commit_guard=self._commit_guard)

        # 保存は一回で完了。一時CSVの削除と編集権の解放は、呼出元のwith終了時に行う。
        self._applied = True
        return value
