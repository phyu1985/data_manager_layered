""" 端末に入力されたパスワードから、CSVへ貼り付ける値を生成する。
"""
from getpass import GetPassWarning, getpass
import warnings

from pydantic import SecretStr

from UseCase.login import hash_password


def read_password(prompt: str) -> SecretStr:
    """ 入力を表示できる状態に切り替わりそうな場合は、入力せずに終了する。
    """
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        try:
            return SecretStr(getpass(prompt))
        except GetPassWarning:
            raise SystemExit("パスワードを非表示で入力できる端末から実行してください") from None


def main():
    """ 端末で入力したパスワードを確認し、password_hash列用の値を表示する。
    """
    password = read_password("新しいパスワード: ")
    if password != read_password("確認のため再入力: "):
        raise SystemExit("パスワードが一致しません")

    try:
        print(hash_password(password))
    except ValueError as error:
        raise SystemExit(str(error)) from None


if __name__ == "__main__":
    main()
