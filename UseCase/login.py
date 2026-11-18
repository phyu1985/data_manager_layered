""" 利用者選択の模擬処理。パスは設定から取得し、一覧は操作中だけ保持する。
"""
from DataManager.accounts import AccountFiles
from DataManager.application_settings import ApplicationSettings
from Domain.accounts import UserModel
from UseCase.application_context import LoginSession


class LoginUseCase:
    """ 一覧を読み、選ばれた利用者を確定する。パスワード認証はこの例の対象外。
    """

    def __init__(self,
        settings: ApplicationSettings,
    ):
        """ 共通設定のフォルダから、今回のログイン操作で選択する一覧を取得する。
        """
        # 一覧はこのUseCaseの寿命だけ保持する。AppContextへFilesや一覧を持ち越さない。
        self._users = tuple(
            AccountFiles(settings.accounts_directory).load(),
        )

    @property
    def users(self) -> tuple[UserModel, ...]:
        """ 選択用の一覧。FilesやRepositoryは画面へ渡さない。
        """
        return self._users

    def select(self,
        user_id: str,
    ) -> LoginSession:
        """ 登録済みのIDだけを選ぶ。選択結果には一覧全体を持ち越さない。
        """
        # 画面から渡されたIDを一覧と照合し、見つかった利用者の情報だけをSessionへ包む。
        for user in self._users:
            if user.user_id == user_id:
                return LoginSession(user=user)

        raise ValueError(f"未登録の利用者です: {user_id}")


def list_users(settings: ApplicationSettings) -> list[UserModel]:
    """ 別のUseCaseで一覧が必要になった場合は、同じ設定から改めて読む。
    """
    # 前のログイン操作で保持した一覧は流用せず、同じパスから現在のファイル内容を取得する。
    return AccountFiles(settings.accounts_directory).load()
