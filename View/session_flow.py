""" ログインから前準備・加工・解析へ遷移する同期の模擬画面。
"""
from pathlib import Path

from UseCase.application_context import AppContext
from UseCase.login import LoginUseCase, list_users
from UseCase.preparation import PreparationEditor, analyze, process


def login_screen(
    context: AppContext,
    user_id: str,
):
    """ 一覧を表示して利用者を確定する。UseCaseはこの操作中だけ保持する。
    """
    # 起動設定のパスから利用者一覧を読み、画面に選択候補を表示する。
    login = LoginUseCase(context.settings)
    print("利用者一覧:", ", ".join(user.user_id for user in login.users))

    # 確定した利用者だけをAppContextへ登録し、後続の画面へ持ち越す。
    context.login = login.select(user_id)
    print("利用者確定:", context.login.user.name)


def run(
    context: AppContext,
    directory: Path,
    *,
    user_id: str = "yamada",
):
    """ Sessionを画面間で引き継ぎ、作業終了時にだけ解放する。
    """
    # 最初にログイン画面の操作を行い、その結果をAppContextへ残す。
    login_screen(context, user_id)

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
            users = list_users(context.settings)
            print("別UseCaseで再読した利用者数:", len(users))
        finally:
            # この例では作業全体の終了・中止で編集データを解放する。ログイン結果は残す。
            # この後withを抜けると、Editorが使っていた編集権も解放される。
            context.preparation = None
