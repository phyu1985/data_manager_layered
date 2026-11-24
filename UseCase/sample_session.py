""" Viewと実行例で使う架空の利用者・測定行を用意する。
"""
from pathlib import Path

from pydantic import SecretStr

from DataManager.accounts import AccountFiles, AccountRecord
from DataManager.application_settings import ApplicationSettings
from DataManager.repositories import ObjectRepository, RowsRepository
from DataManager.storage import Storage
from Domain.models import Settings
from Domain.raw import RawReading
from UseCase.application_context import AppContext, load_context
from UseCase.login import hash_password

SAMPLE_FILE_PASSWORD = "example-only-account-file-key"


def prepare_sample_accounts(directory: Path, *, file_password: str | None = None) -> SecretStr:
    """ 架空の利用者一覧を保存し、デモ用のログインパスワードを返す。
    """
    password = SecretStr("example-only-password")
    users = [
        AccountRecord(user_id="yamada", name="山田 太郎", role="operator", password_hash=hash_password(password)),
        AccountRecord(user_id="sato", name="佐藤 花子", role="reviewer", password_hash=hash_password(password)),
    ]
    AccountFiles(directory, encrypted=file_password is not None).save(users, password=file_password)
    return password


def prepare_sample_session(directory: Path, *, file_password: str | None = None) -> tuple[AppContext, Path, SecretStr]:
    """ 新規の見本領域に、ログインから解析までに必要な入力をそろえる。
    """
    # 初めに共有管理場所を作り、利用者一覧と加工前の測定ファイルを配置する。
    directory.mkdir(parents=True, exist_ok=False)
    Storage.select(directory)
    password = prepare_sample_accounts(directory / "accounts", file_password=file_password)
    dataset = directory / "datasets" / "sample01"
    RowsRepository(model=RawReading, base_directory=dataset).save(
        "readings.csv",
        [RawReading(value=value) for value in (100, 112, 119, 130)],
    )

    # 実運用と同じ起動経路を通すため、相対パスを含む設定を保存して読み直す。
    settings = ApplicationSettings(
        accounts_directory=Path("accounts"),
        datasets_directory=Path("datasets"),
        default_settings=Settings(threshold=10),
    )
    ObjectRepository(model=ApplicationSettings, base_directory=directory).save("application.json", settings)
    return load_context(directory / "application.json"), dataset, password
