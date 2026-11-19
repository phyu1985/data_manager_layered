""" ファイル全体の暗号化を、CSVなどの文法・モデルの版から分離する。
"""
from __future__ import annotations

import os
from typing import cast

from DataManager.errors import ConfigurationError, SerializationError


class FileEncryptionError(SerializationError):
    """ 復号できない内容を、不在や新規データへ読み替えず通知する。
    """


class FileProtection:
    """ 入出力境界の平文・暗号文を変換する。パスやパスワードは保持しない。

    暗号化の有無は構成で固定し、引数の省略で平文へ切り替えない。
    書式版1はscryptとAES-256-GCMを使用し、ヘッダも認証対象にする。
    """

    _MAGIC = b"DMENC\x01"
    _SALT_SIZE = 16
    _NONCE_SIZE = 12

    def __init__(self, *, encrypted: bool = False):
        """ 暗号化方針だけを固定し、秘密情報を構成へ持ち込まない。
        """
        if type(encrypted) is not bool:
            raise ConfigurationError("encryptedはboolで指定してください")
        self._encrypted = encrypted

    @property
    def encrypted(self) -> bool:
        return self._encrypted

    def check_password(self, password: str | None):
        """ 保存先へ触れる前に、構成とパスワードの組合せを確認する。
        """
        if self._encrypted:
            if not isinstance(password, str) or not password:
                raise ConfigurationError("暗号化されたファイルには空でないpasswordが必要です")
        elif password is not None:
            raise ConfigurationError("passwordを使う場合はencrypted=Trueを指定してください")

    @staticmethod
    def _derive_key(password: str, salt: bytes) -> bytes:
        """ 固定プロファイルで鍵を作る。入力ファイルから計算負荷を指定させない。
        """
        try:
            from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
        except ImportError as error:
            raise ConfigurationError("暗号化にはrequirements-encryption.txtを導入してください") from error
        return Scrypt(salt=salt, length=32, n=2**17, r=8, p=1).derive(password.encode("utf-8"))

    def encrypt(self, content: bytes, password: str | None) -> bytes:
        """ 保存のたびにsaltとnonceを作り、内容とヘッダを認証付きで暗号化する。
        """
        self.check_password(password)
        if not self._encrypted:
            return content

        # パスワード自体は収録しない。復号に必要な公開値だけをヘッダへ添える。
        salt = os.urandom(self._SALT_SIZE)
        nonce = os.urandom(self._NONCE_SIZE)
        header = self._MAGIC + salt + nonce
        key = self._derive_key(cast(str, password), salt)
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        return header + AESGCM(key).encrypt(nonce, content, header)

    def decrypt(self, content: bytes, password: str | None) -> bytes:
        """ パスワード誤り・改ざん・平文の取り違えを検出してから内容を返す。
        """
        self.check_password(password)
        if not self._encrypted:
            if content.startswith(self._MAGIC):
                raise FileEncryptionError("暗号化ファイルはencrypted=Trueで読み込んでください")
            return content

        header_size = len(self._MAGIC) + self._SALT_SIZE + self._NONCE_SIZE
        if not content.startswith(self._MAGIC) or len(content) < header_size + 16:
            raise FileEncryptionError("対応する暗号化ファイルではないか、ファイルが破損しています")
        salt = content[len(self._MAGIC):len(self._MAGIC) + self._SALT_SIZE]
        nonce = content[header_size - self._NONCE_SIZE:header_size]
        key = self._derive_key(cast(str, password), salt)
        from cryptography.exceptions import InvalidTag
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        try:
            return AESGCM(key).decrypt(nonce, content[header_size:], content[:header_size])
        except InvalidTag as error:
            raise FileEncryptionError("パスワードが違うか、暗号化ファイルが破損しています") from error
