""" 既存の利用者一覧編集を共通の外部エディタへ接続する。
"""
from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from DataManager.accounts import AccountFiles
from DataManager.storage import Storage
from Domain.accounts import UserModel
from UseCase.external_editing import ExternalEditor, ExternalEditValidationError as AccountEditValidationError


__all__ = ["AccountEditor", "AccountEditValidationError"]


class AccountEditor(ExternalEditor[list[UserModel]]):
    """ user.csvの編集を開き、利用者一覧の独自検証をAccountFilesへ委譲する。
    """

    @classmethod
    @contextmanager
    def open(cls,
        directory: Path,
        *,
        password: str | None = None,
        encrypted: bool = True,
        force: bool = False,
        temporary_directory: Path | None = None,
    ) -> Generator[AccountEditor, None, None]:
        """ 設定済みの共有保存領域で利用者一覧の外部編集を開始する。
        """
        directory = directory.resolve()
        Storage.discover(directory)
        files = AccountFiles(directory, encrypted=encrypted)
        with files.edit(password=password, force=force, temporary_directory=temporary_directory) as document:
            yield cls(document)
