""" 起動設定の読込。パスを保持し、Filesや画面のインスタンスは保持しない。
"""
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from DataManager.repositories import ObjectRepository
from Domain.models import Settings


class ApplicationSettings(BaseModel):
    """ 共通の保存場所と新規設定の初期値。相対パスは設定ファイルから解決する。
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    # Filesを必要時に作るための保存場所。FilesやRepositoryの実体は登録しない。
    accounts_directory: Path
    datasets_directory: Path

    # 新規作業で設定ファイルがない場合の初期値。Sessionへ渡す際にコピーする。
    default_settings: Settings


def load_application_settings(path: Path) -> ApplicationSettings:
    """ JSONの起動設定を読み、起動時のカレントディレクトリに依存しないパスへ揃える。
    """
    # application.jsonをモデルとして読み、パスと初期設定をまとめて取得する。
    source = path.resolve()
    settings = ObjectRepository(
        model=ApplicationSettings,
        base_directory=source.parent,
    ).load(
        source.name,
    )

    # 相対パスはこのJSONの場所を基準に絶対化し、どの画面から呼んでも同じ場所を参照する。
    return ApplicationSettings(
        accounts_directory=(source.parent / settings.accounts_directory).resolve(),
        datasets_directory=(source.parent / settings.datasets_directory).resolve(),
        default_settings=settings.default_settings,
    )
