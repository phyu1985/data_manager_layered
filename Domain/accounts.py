""" 利用者の識別情報。画面・ファイル配置・ログイン手順には依存しない。
"""
from pydantic import BaseModel, ConfigDict, Field


class UserModel(BaseModel):
    """ 一覧と記録で使う利用者。模擬例ではuser_idへ苗字のローマ字を指定する。
    """

    # 一覧から選んだ後に識別情報を書き換えず、記録に使うIDを同じ値で扱う。
    model_config = ConfigDict(frozen=True, extra="forbid")

    # 表示名ではなくuser_idで利用者を選ぶ。IDの重複は一覧を読むAccountFilesが検出する。
    user_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    role: str = Field(min_length=1)
