""" 架空の利用者と入力を用意し、AppContext・Files・Sessionの受け渡しを動かす。
"""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic import SecretStr

from DataManager.accounts import AccountFiles, AccountRecord
from DataManager.application_settings import ApplicationSettings
from DataManager.preparation.files import PreparationFiles
from DataManager.repositories import ObjectRepository, RowsRepository
from DataManager.storage import Storage
from Domain.models import Settings
from Domain.raw import RawReading
from UseCase.application_context import load_context
from UseCase.login import LoginAuthenticationError, LoginConflictError, LoginUseCase, hash_password
from View.session_flow import run


def check_login(settings: ApplicationSettings, password: SecretStr):
    """ 認証の拒否、ログイン中の競合、解放後と例外後の再ログインを確認する。
    """
    # 別の画面・起動に相当する二つのUseCaseを用意し、認証とログイン中の排他を分けて確認する。
    first = LoginUseCase(settings)
    second = LoginUseCase(settings)
    try:
        with second.open("yamada", SecretStr("wrong-example-password")):
            raise AssertionError("誤ったパスワードでログインできました")
    except LoginAuthenticationError:
        print("誤ったパスワードでのログインを拒否しました")

    with first.open("yamada", password):
        # 同じ利用者の重複ログインは拒否し、別の利用者は同時にログインできることを比べる。
        lock, = (settings.accounts_directory / "login_locks").glob("*.lock")
        print("ログイン中のロック:", lock.relative_to(settings.accounts_directory))
        try:
            with second.open("yamada", password):
                raise AssertionError("同じユーザーが二重ログインできました")
        except LoginConflictError as error:
            print("同じユーザーの二度目のログイン:", error)
        with second.open("sato", password) as session:
            assert session.user.role == "reviewer"
            print("別のユーザーでは同時にログインできました")

    try:
        with second.open("yamada", password) as session:
            assert session.user.user_id == "yamada"
            assert lock.exists()
            print("ログアウト後は同じ.lockファイルでログインできました")

            # 作業中の例外でもログイン権が解放され、同じ利用者で再開できることを確認する。
            raise InterruptedError("実行例で意図的に中断")
    except InterruptedError:
        pass
    with first.open("yamada", password):
        print("例外による終了後も再ログインできました")


def sample(directory: Path):
    """ 模擬入力を用意し、画面遷移を実行して保存結果と残る状態を確認する。
    """
    # 既存データへ触れない新規フォルダを作り、共通の編集権・ロック管理場所を登録する。
    # 以降のFilesとEditorは、この保存領域の管理場所を使って読み書きする。
    directory.mkdir(parents=True, exist_ok=False)
    Storage.select(directory)

    # ログイン画面で参照する架空の利用者一覧を、accounts/user.csvへ保存する。
    accounts = directory / "accounts"
    password = SecretStr("example-only-password")
    users = [
        AccountRecord(user_id="yamada", name="山田 太郎", role="operator", password_hash=hash_password(password)),
        AccountRecord(user_id="sato", name="佐藤 花子", role="reviewer", password_hash=hash_password(password)),
    ]
    assert users[0].password_hash != users[1].password_hash
    AccountFiles(accounts).save(users)
    assert password.get_secret_value() not in (accounts / "user.csv").read_text(encoding="utf-8-sig")

    # 加工前の必須入力を、datasets/sample01/readings.csvへ保存する。
    # 設定と加工結果はまだ作らず、Filesが不在を補完・保持する流れも確認する。
    dataset = directory / "datasets" / "sample01"
    RowsRepository(model=RawReading, base_directory=dataset).save(
        "readings.csv",
        [RawReading(value=value) for value in (100, 112, 119, 130)],
    )

    # 起動時の共通パスと初期設定を、架空のapplication.jsonとして用意する。
    settings = ApplicationSettings(
        accounts_directory=Path("accounts"),
        datasets_directory=Path("datasets"),
        default_settings=Settings(threshold=10),
    )
    ObjectRepository(model=ApplicationSettings, base_directory=directory).save(
        "application.json",
        settings,
    )

    # アプリ起動を模擬し、設定を再読してAppContextを生成する。
    context = load_context(directory / "application.json")

    # ログイン→前準備→加工→解析の模擬画面を実行する。
    # 各UseCaseがSessionを編集し、明示的な保存操作でFilesへ渡す流れはView側で追える。
    check_login(context.settings, password)
    run(context, dataset, user_id="yamada", password=password)

    # 一連の処理で保存した内容をFilesで再読し、結果とAppContextの状態を確認する。
    restored = PreparationFiles(dataset).load(
        default_settings=context.settings.default_settings,
    )
    assert context.login is None
    assert context.preparation is None
    assert context.settings.default_settings.threshold == 10
    assert restored.settings.threshold == 18 and restored.measurements is not None
    assert len(restored.measurements) == 4
    print("作業終了後:", "ログアウトし、前準備Sessionも解放")
    print("出力先:", directory.resolve())


def main():
    """ 出力先の指定を受け、結果を残すか一時フォルダで確認するかを選ぶ。
    """
    parser = argparse.ArgumentParser(description="設定・Sessionを引き継ぐ模擬画面")
    parser.add_argument("output_directory", type=Path, nargs="?")
    directory = parser.parse_args().output_directory

    # 引数なしなら終了時に片付け、指定があれば出力を残して中身を確認できるようにする。
    if directory is None:
        with TemporaryDirectory() as temporary:
            sample(Path(temporary) / "application")
    else:
        sample(directory)


if __name__ == "__main__":
    main()

