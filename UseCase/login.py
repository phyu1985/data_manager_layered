""" 利用者情報を照合し、作業中のログインを共有ロックで排他する。
"""
from collections.abc import Generator
from contextlib import contextmanager

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from pydantic import SecretStr

from DataManager.accounts import AccountFiles
from DataManager.application_settings import ApplicationSettings
from DataManager.errors import SerializationError
from DataManager.login_locks import LoginConflictError as LoginConflictError, hold_login_lock
from Domain.accounts import UserModel
from UseCase.application_context import LoginSession


class LoginAuthenticationError(ValueError):
    """ 指定された利用者と入力パスワードの組で認証できなかった。
    """


def hash_password(password: SecretStr) -> str:
    """ CSVのpassword_hash列に保存するArgon2idの文字列を作る。
    """
    if not password:
        raise ValueError("空のパスワードは設定できません")

    # ランダムなソルトと計算設定はライブラリが生成する文字列に含まれる。
    return PasswordHasher().hash(password.get_secret_value())


class LoginUseCase:
    """ 利用者一覧の読込をAccountFilesへ、ログインの排他を共有ロックへ委ねる。
    """

    def __init__(self,
        settings: ApplicationSettings,
        *,
        encrypted: bool = False,
        password: str | None = None,
    ):
        """ 読み込む利用者ファイルと、暗号化ファイル用のパスワードを指定する。
        """
        self._directory = settings.accounts_directory.resolve()
        self._files = AccountFiles(self._directory, encrypted=encrypted)
        self._file_password = SecretStr(password) if password is not None else None

    def _read_file_password(self) -> str | None:
        return self._file_password.get_secret_value() if self._file_password is not None else None

    @property
    def users(self) -> tuple[UserModel, ...]:
        """ 画面用の識別情報だけを返す。
        """
        return tuple(account.user for account in self._files.load(password=self._read_file_password()))

    @contextmanager
    def open(self, user_id: str, password: SecretStr) -> Generator[LoginSession, None, None]:
        """ 照合に成功した利用者を、呼出元のwithが終わるまでログイン状態にする。
        """
        # ログインごとに最新の一覧を読み、未設定のアカウントと誤った入力は同じ応答で拒否する。
        accounts = self._files.load(password=self._read_file_password())
        account = next((account for account in accounts if account.user_id == user_id), None)
        if account is None or account.password_hash is None:
            raise LoginAuthenticationError("ユーザーIDまたはパスワードが正しくありません")

        try:
            PasswordHasher().verify(account.password_hash, password.get_secret_value())
        except VerifyMismatchError:
            raise LoginAuthenticationError("ユーザーIDまたはパスワードが正しくありません") from None
        except (InvalidHashError, VerificationError):
            raise SerializationError("user.csvのpassword_hashを検証できません") from None

        # 認証が成功してからロックを取得し、画面遷移を含むログイン全体に保持する。
        with hold_login_lock(self._directory, account.user_id):
            yield LoginSession(user=account.user)


def list_users(
    settings: ApplicationSettings,
    *,
    encrypted: bool = False,
    password: str | None = None,
) -> list[UserModel]:
    """ 別のUseCaseで一覧が必要になった場合は、同じ設定から改めて読む。
    """
    accounts = AccountFiles(settings.accounts_directory, encrypted=encrypted).load(password=password)
    return [account.user for account in accounts]
