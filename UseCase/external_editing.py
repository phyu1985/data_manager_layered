""" 外部テキストエディタで行文書・テキストを編集または参照する。
"""
from __future__ import annotations

from collections.abc import Generator, Sequence
from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
from typing import Generic, TypeVar

from DataManager.documents import RowsDocument
from DataManager.errors import ConfigurationError, SerializationError
from DataManager.external_editing import ExternalEditConflictError, PlaintextEdit, view_plaintext
from DataManager.model_conversion import ModelValue
from DataManager.repositories import RepositoryMetadata, RowsRepository
from DataManager.versioning import VersionedRowsRepository

Value = TypeVar("Value")


class ExternalEditValidationError(ValueError):
    """ 原本を維持し、同じ作業コピーで修正・再試行できるエラー。
    """


class ExternalViewer:
    """ 作業コピーのパスを公開し、指定された外部エディタで開く。
    """

    def __init__(self, path: Path):
        self._path = path

    @property
    def path(self) -> Path:
        """ withの中で参照できる作業コピーのパス。
        """
        if not self._path.is_file():
            raise RuntimeError("作業コピーは利用できません")
        return self._path

    def launch(self, command: Sequence[str] | None = None) -> subprocess.Popen[bytes]:
        """ Windowsではメモ帳が既定。作業用パスを引数の末尾に加えて起動する。
        """
        path = self.path
        if command is None:
            if os.name != "nt":
                raise ConfigurationError("Windows以外ではエディタのcommandを指定してください")
            executable = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "notepad.exe"
            command = (str(executable),)
        if isinstance(command, str) or not command or not all(command):
            raise ConfigurationError("commandは実行ファイルと引数の一覧で指定してください")

        return subprocess.Popen([*command, str(path)], shell=False)


class ExternalEditor(ExternalViewer, Generic[Value]):
    """ 明示的な反映を受け付け、検証と原本への置換を作業セッションへ委譲する。
    """

    def __init__(self, document: PlaintextEdit[Value]):
        super().__init__(document.path)
        self._document = document

    @property
    def path(self) -> Path:
        return self._document.path

    def apply(self) -> Value:
        """ 編集結果を検証して反映する。検証失敗時は同じコピーで再試行できる。
        """
        try:
            return self._document.apply()
        except ExternalEditConflictError:
            raise
        except (SerializationError, UnicodeError, OSError) as error:
            raise ExternalEditValidationError(str(error)) from error


@contextmanager
def edit_rows(
    repository: RowsRepository[ModelValue, RepositoryMetadata] | VersionedRowsRepository[RepositoryMetadata, ModelValue],
    path: str | Path,
    *,
    password: str | None = None,
    force: bool = False,
    temporary_directory: Path | None = None,
) -> Generator[ExternalEditor[RowsDocument[RepositoryMetadata, ModelValue]], None, None]:
    """ Repositoryで登録したテキスト形式・本文・メタの設定で編集する。
    """
    with repository.edit_external(path, password=password, force=force, temporary_directory=temporary_directory) as document:
        yield ExternalEditor(document)


@contextmanager
def view_rows(
    repository: RowsRepository[ModelValue, RepositoryMetadata] | VersionedRowsRepository[RepositoryMetadata, ModelValue],
    path: str | Path,
    *,
    password: str | None = None,
    temporary_directory: Path | None = None,
) -> Generator[ExternalViewer, None, None]:
    """ 行文書を保存形式のまま外部エディタで参照する。
    """
    with repository.view_external(path, password=password, temporary_directory=temporary_directory) as working_path:
        yield ExternalViewer(working_path)


@contextmanager
def edit_text(
    path: Path,
    *,
    encoding: str = "utf-8",
    encrypted: bool = False,
    password: str | None = None,
    force: bool = False,
    temporary_directory: Path | None = None,
) -> Generator[ExternalEditor[str], None, None]:
    """ 文字コードで検証し、編集後のテキスト原文を反映する。
    """
    def validate(content: bytes) -> str:
        return content.decode(encoding)

    with PlaintextEdit[str].open(
        path,
        encrypted=encrypted,
        password=password,
        validate=validate,
        force=force,
        temporary_directory=temporary_directory,
    ) as document:
        yield ExternalEditor(document)


@contextmanager
def view_text(
    path: Path,
    *,
    encrypted: bool = False,
    password: str | None = None,
    temporary_directory: Path | None = None,
) -> Generator[ExternalViewer, None, None]:
    """ テキストの原文を読み取り専用の一時コピーで参照する。
    """
    with view_plaintext(path, encrypted=encrypted, password=password, temporary_directory=temporary_directory) as working_path:
        yield ExternalViewer(working_path)
