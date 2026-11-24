""" ログインから前準備・加工・解析へ遷移する同期の模擬画面。
"""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic import SecretStr

from UseCase.application_context import AppContext, load_context
from UseCase.login import LoginAuthenticationError, LoginConflictError, LoginUseCase, list_users
from UseCase.preparation import PreparationEditor, analyze, process
from UseCase.sample_session import SAMPLE_FILE_PASSWORD, prepare_sample_session
from View.password_hash import read_password


def run(
    context: AppContext,
    directory: Path,
    *,
    user_id: str,
    password: SecretStr,
    file_password: SecretStr | None = None,
):
    """ ログイン中の排他を保ったまま各画面を実行し、正常終了・例外時にログアウトする。
    """
    if context.login is not None:
        raise RuntimeError("この画面はすでにログインしています")

    account_file_password = file_password.get_secret_value() if file_password is not None else None
    login = LoginUseCase(
        context.settings,
        encrypted=file_password is not None,
        password=account_file_password,
    )
    # 編集作業を閉じるまでは、ログイン権も画面をまたいで保持する。
    with login.open(user_id, password) as session:
        context.login = session
        try:
            print("ログイン:", session.user.name)
            _run_preparation(context, directory, file_password=account_file_password)
        finally:
            context.login = None


def _run_preparation(context: AppContext, directory: Path, *, file_password: str | None):
    """ 前準備から再解析まで、同じ作業データを引き継いで保存する。
    """
    # withの範囲を一画面ではなく編集作業全体にする。画面を移っても編集権は同じまま保つ。
    with PreparationEditor.open(context.settings, directory) as editor:
        # Filesが組み立てた編集データを登録し、各画面から同じSessionを参照できるようにする。
        context.preparation = editor.session
        try:
            # 前準備画面：必要な入力と設定が揃った状態を、加工処理へ引き渡す。
            session = context.preparation
            print("前準備:", session.directory.name, "未加工:", session.measurements is None)

            # 加工画面：UseCaseがPresetsを作って処理し、結果をSessionへ反映する。
            # この例では加工完了後の保存操作を明示的に呼び、保存したファイル名を表示する。
            process(session)
            saved_files = editor.save(session)
            print("加工後の保存:", saved_files)

            # 編集せず再保存し、ファイルを再読・比較すると更新対象がないことを確認する。
            saved_files = editor.save(session)
            print("変更なしで再保存:", saved_files)

            # 解析画面：条件を変更し、同じSessionから解析用Presetsを作り直す。
            session.settings.threshold = 18
            summary = analyze(session)
            print("解析の確認順:", summary.order)
            saved_files = editor.save(session)
            print("解析後の保存:", saved_files)

            # 再解析画面：同じ条件で処理し、保存内容が同じなら書き直さないことを確認する。
            analyze(session)
            saved_files = editor.save(session)
            print("同条件で再解析後の保存:", saved_files)

            # 別のUseCaseでも、共通設定からFilesを作り直して利用者一覧を参照できる。
            users = list_users(
                context.settings,
                encrypted=file_password is not None,
                password=file_password,
            )
            print("別UseCaseで再読した利用者数:", len(users))
        finally:
            # 編集データを外し、withを閉じてから外側のrunでログアウトする。
            context.preparation = None


def main():
    """ 設定と対象を指定してログインし、同じ画面の流れを実行する。
    """
    parser = argparse.ArgumentParser(description="ログインして前準備から解析まで実行")
    parser.add_argument("settings", type=Path, nargs="?", help="application.jsonの場所。省略時はサンプル")
    parser.add_argument("directory", type=Path, nargs="?", help="作業対象のフォルダ")
    parser.add_argument("user_id", nargs="?", help="ログインするユーザーID")
    parser.add_argument("--encrypted-accounts", action="store_true", help="user.csvの復号パスワードも入力")
    arguments = parser.parse_args()

    # 対象が未指定なら、架空の利用者と測定入力で実際のログイン・保存を通す。
    if arguments.settings is None:
        with TemporaryDirectory(prefix="dml-") as temporary:
            key = SAMPLE_FILE_PASSWORD if arguments.encrypted_accounts else None
            context, directory, password = prepare_sample_session(Path(temporary) / "session", file_password=key)
            print("一時領域で架空の利用者としてログインします。")
            run(
                context,
                directory,
                user_id="yamada",
                password=password,
                file_password=SecretStr(key) if key is not None else None,
            )
        print("ログアウトし、一時領域を片付けました。")
        return

    if arguments.directory is None or arguments.user_id is None:
        parser.error("実データで実行する場合は、設定・作業フォルダ・ユーザーIDをすべて指定してください")

    context = load_context(arguments.settings)
    file_password = read_password("CSVの復号パスワード: ") if arguments.encrypted_accounts else None
    password = read_password("ログインパスワード: ")
    try:
        run(
            context,
            arguments.directory,
            user_id=arguments.user_id,
            password=password,
            file_password=file_password,
        )
    except (LoginAuthenticationError, LoginConflictError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
