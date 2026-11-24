""" ガードの寿命を観察するため、架空のファイルに対してStorageを操作する。
"""
from contextlib import ExitStack
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from DataManager.storage import EditSession, Storage


class StorageObservation(BaseModel):
    """ 画面で表示するファイルの場所と、読み取れた内容。
    """

    model_config = ConfigDict(frozen=True)

    label: str
    path: Path | None
    content: str


class StorageSample:
    """ 観察中だけガードを保持し、ファイルの現物を読む操作と排他を分ける。
    """

    def __init__(self, directory: Path):
        # 一時出力を既存領域の管理場所へ混ぜない。CLIと同じ構成で、管理フォルダはsettings配下へ置く。
        directory = directory.resolve()
        if Storage.find(directory.parent) is not None:
            raise ValueError("既存の保存領域の外に、新規の出力先を指定してください")
        directory.mkdir(parents=True, exist_ok=False)
        self._storage = Storage.initialize(directory, control_directory="settings/application_control")
        self._target = directory / "work-a" / "notes.txt"
        self._target.parent.mkdir()
        self._target.write_text("最初のサンプルデータ\n", encoding="utf-8")

        # ファイル用ガードと編集権は寿命が独立する。保存確定だけは編集権の内側で保持する。
        self._file = ExitStack()
        self._edit = ExitStack()
        self._commit = ExitStack()
        self._file_held = False
        self._session: EditSession | None = None
        self._committing = False

    @property
    def root(self) -> Path:
        return self._storage.root

    @property
    def file_held(self) -> bool:
        return self._file_held

    @property
    def editing(self) -> bool:
        return self._session is not None

    @property
    def committing(self) -> bool:
        return self._committing

    def acquire_file(self):
        """ 保存用ガードを取得し、次のボタン操作まで保持する。
        """
        self._file.enter_context(self._storage.file_guard(self._target, timeout=0))
        self._file_held = True

    def release_file(self):
        try:
            self._file.close()
        finally:
            self._file_held = False

    def probe_file(self):
        """ 別の窓口から、同じパスを読むためのガードを待たずに試す。
        """
        with Storage.discover(self._target.parent).file_guard(self._target, timeout=0, purpose="read"):
            pass

    def write_direct(self):
        """ データ本体への直接操作が管理用ガードを通らないことを示す。
        """
        with self._target.open("a", encoding="utf-8") as stream:
            stream.write("Pathで直接追記しました\n")

    def start_edit(self):
        """ フォルダの所有者登録を作り、次のボタン操作まで残す。
        """
        self._session = self._edit.enter_context(self._storage.edit(self._target.parent))

    def probe_edit(self):
        """ 先に開いた編集と同じフォルダを、別の窓口から開いてみる。
        """
        if self._committing:
            raise ValueError("保存確定ガードを解放してから、別の窓口で編集権を試してください")
        with Storage.discover(self._target.parent).edit(self._target.parent):
            pass

    def begin_commit(self):
        """ 保存確定の区間を観察できるよう、ガード取得後に呼び出し元へ戻る。
        """
        if self._session is None:
            raise ValueError("先にフォルダの編集権を取得してください")
        self._commit.enter_context(self._session.commit_guard(self._target))
        self._committing = True

    def finish_commit(self):
        """ 編集ガードを保持して追記し、保存確定の区間を閉じる。
        """
        if not self._committing:
            raise ValueError("先に保存確定ガードを取得してください")
        try:
            with self._target.open("a", encoding="utf-8") as stream:
                stream.write("commit_guardの内側で保存しました\n")
        finally:
            self._release_commit()

    def _release_commit(self):
        try:
            self._commit.close()
        finally:
            self._committing = False

    def finish_edit(self):
        # 編集権を返す処理も短いガードを使うため、保存確定ガードを先に解放する。
        try:
            with ExitStack() as stack:
                stack.callback(self._edit.close)
                self._release_commit()
        finally:
            self._session = None

    def close(self):
        # どちらかで解放エラーが起きても、残りの後始末を続ける。
        with ExitStack() as stack:
            stack.callback(self.release_file)
            self.finish_edit()

    def observations(self) -> tuple[StorageObservation, ...]:
        """ 実ファイルの存在と内容を調べる。参照時に別の編集ガードを取らない。
        """
        control = self._storage.control_directory
        guards = control / "guards"
        return (
            self._observe("データ本体", self._target),
            self._observe("ファイル用 .lock", next(guards.glob("file-*.lock"), None)),
            self._observe("保存確定時の .lock", next(guards.glob("editor-*.lock"), None)),
            self._observe("編集権の所有者JSON", next((control / "editors").glob("*.json"), None)),
        )

    @staticmethod
    def _observe(label: str, path: Path | None) -> StorageObservation:
        if path is None or not path.is_file():
            return StorageObservation(label=label, path=None, content="ファイルはありません。")

        # Windowsでは排他中の.lockを直接読めない場合がある。同じ内容を記録した診断用JSONへ切り替える。
        try:
            content = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as error:
            diagnostic = path.with_name(path.name + ".info.json")
            try:
                content = f"診断用JSON: {diagnostic.name}\n\n{diagnostic.read_text(encoding='utf-8')}"
            except (OSError, UnicodeError):
                content = f"内容を読めませんでした。{error}"
        return StorageObservation(label=label, path=path, content=content)
