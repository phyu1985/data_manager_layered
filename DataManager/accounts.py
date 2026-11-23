""" 利用者一覧の配置と読取をまとめる。一覧を内部キャッシュしない。
"""
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from pathlib import Path

from argon2 import Type, extract_parameters
from argon2.exceptions import InvalidHashError
from pydantic import ConfigDict, Field, field_validator

from DataManager.errors import SerializationError
from DataManager.external_editing import PlaintextEdit
from DataManager.file_io import CommitGuard
from DataManager.repositories import RowsRepository
from DataManager.serializers.csv import CsvSerializer
from Domain.accounts import UserModel


class AccountRecord(UserModel):
    """ CSVに保存するアカウント。画面にはuserで取り出した識別情報を渡す。
    """

    model_config = ConfigDict(hide_input_in_errors=True)
    password_hash: str | None = Field(default=None, repr=False)

    @field_validator("password_hash", mode="before")
    @classmethod
    def _validate_password_hash(cls, value: object) -> str | None:
        """ 旧CSVや空欄を未設定として扱い、設定済みの列にはArgon2id形式を要求する。
        """
        if value is None or value == "":
            return None
        if isinstance(value, str):
            try:
                parameters = extract_parameters(value)
            except (InvalidHashError, ValueError):
                pass
            else:
                if parameters.type == Type.ID:
                    return value

        raise ValueError("password_hashには生成コマンドが出力したArgon2idハッシュを指定してください")

    @property
    def user(self) -> UserModel:
        return UserModel(user_id=self.user_id, name=self.name, role=self.role)


class AccountFiles:
    """ user.csvを必要な場面で読み直す。認証やログイン状態の保持は担当しない。
    """

    def __init__(self, directory: Path, *, encrypted: bool = False, commit_guard: CommitGuard | None = None):
        """ 利用者情報のフォルダと、CSVを復元するモデルを指定する。
        """
        # メモ帳のUTF-8保存はBOMあり・なしの両方を受け付ける。
        self._users = RowsRepository(
            model=AccountRecord,
            base_directory=directory,
            encrypted=encrypted,
            commit_guard=commit_guard,
            serializers_by_extension={".csv": CsvSerializer(encoding="utf-8-sig")},
        )

    def load(self, *, password: str | None = None) -> list[AccountRecord]:
        """ 認証用の一覧を読み、IDを一意に選択できることを確認する。
        """
        return self._validate_users(self._users.load("user.csv", password=password))

    @staticmethod
    def _validate_users(users: list[AccountRecord]) -> list[AccountRecord]:
        """ 通常読込と外部編集で同じIDの一意性を保証する。
        """
        # 同じIDの利用者が複数いる状態を拒否し、後の選択が一意に決まるようにする。
        identifiers = [user.user_id for user in users]
        if len(identifiers) != len(set(identifiers)):
            raise SerializationError("user.csvのuser_idが重複しています")

        return users

    def save(self, users: Sequence[UserModel], *, password: str | None = None, overwrite: bool = False):
        """ 新規作成や明示的な全件更新を行う。暗号化方針は構成から変えない。
        """
        # 旧来の識別情報だけで新規作成した行は、パスワード未設定のまま保存する。
        accounts = [
            user if isinstance(user, AccountRecord) else AccountRecord(user_id=user.user_id, name=user.name, role=user.role)
            for user in users
        ]
        self._users.save("user.csv", self._validate_users(accounts), password=password, overwrite=overwrite)

    @contextmanager
    def edit(self,
        *,
        password: str | None = None,
        force: bool = False,
        temporary_directory: Path | None = None,
    ) -> Generator[PlaintextEdit[list[UserModel]], None, None]:
        """ 外部編集セッションにuser.csvの配置と利用者の検証規則を渡す。
        """
        with self._users.edit_external(
            "user.csv",
            decode=lambda document: [account.user for account in self._validate_users(document.rows)],
            password=password,
            force=force,
            temporary_directory=temporary_directory,
        ) as editing:
            yield editing
