""" 架空の利用者と入力を用意し、AppContext・Files・Sessionの受け渡しを動かす。
"""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from DataManager.application_settings import ApplicationSettings
from DataManager.preparation.files import PreparationFiles
from DataManager.repositories import ObjectRepository, RowsRepository
from DataManager.storage import Storage
from Domain.accounts import UserModel
from Domain.models import Settings
from Domain.raw import RawReading
from UseCase.application_context import load_context
from View.session_flow import run


def sample(directory: Path):
    """ 模擬入力を用意し、画面遷移を実行して保存結果と残る状態を確認する。
    """
    # 既存データへ触れない新規フォルダを作り、共通の編集権・ロック管理場所を登録する。
    # 以降のFilesとEditorは、この保存領域の管理場所を使って読み書きする。
    directory.mkdir(parents=True, exist_ok=False)
    Storage.select(directory)

    # ログイン画面で参照する架空の利用者一覧を、accounts/user.csvへ保存する。
    accounts = directory / "accounts"
    RowsRepository(model=UserModel, base_directory=accounts).save(
        "user.csv",
        [
            UserModel(user_id="yamada", name="山田 太郎", role="operator"),
            UserModel(user_id="sato", name="佐藤 花子", role="reviewer"),
        ],
    )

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
    run(context, dataset)

    # 一連の処理で保存した内容をFilesで再読し、結果とAppContextの状態を確認する。
    restored = PreparationFiles(dataset).load(
        default_settings=context.settings.default_settings,
    )
    assert context.login is not None and context.login.user.user_id == "yamada"
    assert context.preparation is None
    assert context.settings.default_settings.threshold == 10
    assert restored.settings.threshold == 18 and restored.measurements is not None
    assert len(restored.measurements) == 4
    print("作業終了後:", "ログインは保持、前準備Sessionは解放")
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

