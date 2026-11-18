""" 利用者一覧の配置と読取をまとめる。一覧を内部キャッシュしない。
"""
from pathlib import Path

from DataManager.errors import SerializationError
from DataManager.repositories import RowsRepository
from Domain.accounts import UserModel


class AccountFiles:
    """ user.csvを必要な場面で読み直す。認証やログイン状態の保持は担当しない。
    """

    def __init__(self,
        directory: Path,
    ):
        """ 利用者情報のフォルダと、CSVを復元するモデルを指定する。
        """
        self._users = RowsRepository(
            model=UserModel,
            base_directory=directory,
        )

    def load(self) -> list[UserModel]:
        """ 必須の一覧を読み、IDを一意に選択できることを確認する。
        """
        # 一覧は呼出時に読み直す。必須ファイルがなければ、そのエラーを呼出側へ返す。
        users = self._users.load("user.csv")

        # 同じIDの利用者が複数いる状態を拒否し、後の選択が一意に決まるようにする。
        identifiers = [user.user_id for user in users]
        if len(identifiers) != len(set(identifiers)):
            raise SerializationError("user.csvのuser_idが重複しています")

        return users
