""" 利用者一覧の外部編集を、編集権の取得から検証・反映までまとめる。
"""
from __future__ import annotations

from collections.abc import Generator, Sequence
from contextlib import contextmanager
import os
from pathlib import Path
import subprocess

from DataManager.accounts import AccountFiles
from DataManager.errors import ConfigurationError, SerializationError
from DataManager.external_editing import ExternalEditConflictError, PlaintextEdit
from DataManager.storage import EditSession, Storage
from Domain.accounts import UserModel


class AccountEditValidationError(ValueError):
    """ 元ファイルを変えず、同じ編集で修正・再試行できるエラー。
    """


class AccountEditor:
    """ 外部編集の操作窓口。画面は開く・反映・取消を決め、保存の手順はここへ任せる。

    エディタのプロセス終了は完了条件にしない。画面が完了を受け取りapplyを呼ぶ。
    """

    def __init__(self, document: PlaintextEdit[list[UserModel]], edit_session: EditSession):
        """ 編集用文書と、その反映を許可する権利を対応付ける。
        """
        self._document = document
        self._edit_session = edit_session

    @classmethod
    @contextmanager
    def open(cls,
        directory: Path,
        *,
        password: str | None = None,
        encrypted: bool = True,
        force: bool = False,
        temporary_directory: Path | None = None,
    ) -> Generator[AccountEditor, None, None]:
        """ 利用者一覧を編集できる状態にし、呼出元のwithが終わるまで維持する。

        openは編集の準備だけを行う。エディタ起動はlaunch、検証と保存はapplyで明示する。
        """
        # with AccountEditor.open(...)へ入ると、まずyieldまでの準備が実行される。
        # 1. 保存領域の共通管理場所を探す。アプリの配置先には編集権を作らない。
        directory = directory.resolve()
        storage = Storage.discover(directory)

        # 2. この利用者フォルダの編集権を取得し、呼出元のwithが終わるまで保持する。
        with storage.edit(directory, force=force) as edit_session:
            # 保存確定時にも編集権を確認できるよう、検証処理をAccountFilesへ渡す。
            # commit_guardはここでは実行されず、後のapplyによるファイル置換時に呼ばれる。
            files = AccountFiles(directory, encrypted=encrypted, commit_guard=edit_session.commit_guard)

            # 3. user.csvを復号し、端末の一時領域に編集用CSVを用意する。
            # documentはCSVのモデルではなく、一時ファイルと反映操作を持つPlaintextEdit。
            with files.edit(password=password, temporary_directory=temporary_directory) as document:
                # 復号中に強制引継ぎされていないことを確認してから、編集操作を許可する。
                edit_session.check()

                # 4. AccountEditorを作り、呼出元の「as editor」へ渡す。
                # ここでopenの処理が一時停止し、呼出元のwith内でlaunchやapplyが実行される。
                # withを抜けると内側から片付ける：一時CSVの削除 → 編集権の解放。
                # applyを呼ばずに抜けた場合は取消となり、元ファイルへは保存しない。
                yield cls(document, edit_session)

    @property
    def path(self) -> Path:
        """ 起動するエディタへ渡すパス。表示する場合も編集期間内だけ使用する。
        """
        return self._document.path

    def launch(self, command: Sequence[str] | None = None) -> subprocess.Popen[bytes]:
        """ 待機せずに起動する。Windowsはメモ帳、他の環境は実行コマンドを明示する。
        """
        # openで用意した編集用CSVを開く。共有先の暗号化ファイルはエディタへ渡さない。
        self._edit_session.check()
        if command is None:
            if os.name != "nt":
                raise ConfigurationError("Windows以外ではエディタのcommandを指定してください")
            executable = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "notepad.exe"
            command = (str(executable),)
        if isinstance(command, str) or not command or not all(command):
            raise ConfigurationError("commandは実行ファイルと引数の一覧で指定してください")

        # シェルを介さず、編集用パスだけを渡す。パスワードをプロセス引数へ含めない。
        # 起動直後に戻るため、画面の完了操作でapplyを呼ぶ。終了待ちによる自動保存はしない。
        return subprocess.Popen([*command, str(self.path)], shell=False)

    def apply(self) -> list[UserModel]:
        """ 画面の完了操作で検証・反映する。検証エラーなら修正して再試行できる。
        """
        # 検証前と保存確定時の両方で権利を確認し、強制引継ぎされた画面の保存を拒否する。
        self._edit_session.check()

        # PlaintextEditへ「一時CSVの読取 → 利用者検証 → 暗号化 → 保存」を委譲する。
        try:
            return self._document.apply()
        except ExternalEditConflictError:
            # 原本が変わった競合は、同じ編集で再試行せず開き直す必要がある。
            raise
        except (SerializationError, UnicodeError, OSError) as error:
            # 型・ID重複・読書きの失敗は画面へ伝える。with内に留まれば一時CSVは残る。
            raise AccountEditValidationError(str(error)) from error
