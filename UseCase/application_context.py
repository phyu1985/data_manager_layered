""" 画面遷移をまたぐ設定と作業データの参照。Filesや編集権は保持しない。
"""
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from DataManager.application_settings import ApplicationSettings, load_application_settings
from DataManager.preparation.session import PreparationSession
from Domain.accounts import UserModel


class LoginSession(BaseModel):
    """ 認証済みの利用者の識別情報。ログインの排他はこのモデルの外側で保持する。
    """

    model_config = ConfigDict(extra="forbid")

    # 一覧全体ではなく確定した利用者だけを残し、後続の画面で同じ識別情報を使う。
    user: UserModel


class AppContext(BaseModel):
    """ 設定と引継ぎが必要なSessionを保持する。画面遷移そのものは実行しない。
    """

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    # 起動中に共通で使うパスと初期値。Filesは必要なUseCaseで都度生成する。
    settings: ApplicationSettings

    # ログイン操作の完了後に登録し、作業を終えてもログアウトまでは保持する。
    login: LoginSession | None = None

    # 前準備から加工・解析まで引き継ぐ編集データ。作業全体の終了・中止時にNoneへ戻す。
    preparation: PreparationSession | None = None


def load_context(path: Path) -> AppContext:
    """ 起動設定を読み、まだログイン・作業を開始していない状態を作る。
    """
    # ファイルから起動設定を読み、ログイン・前準備のSessionが未登録のContextを返す。
    return AppContext(
        settings=load_application_settings(path),
    )
