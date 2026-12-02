""" ガードの寿命を観察するため、架空のファイルに対してStorageを操作する。
"""
from contextlib import ExitStack
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from DataManager.repositories import ObjectRepository
from DataManager.storage import EditHandle, Storage
from UseCase.storage_dashboard import StorageFolders


class StorageObservation(BaseModel):
    """ 画面で表示するファイルの場所と、読み取れた内容。
    """

    model_config = ConfigDict(frozen=True)

    label: str
    path: Path | None
    content: str


class FinalizationDemoResult(BaseModel):
    """ 画面から読み書きする架空の結果ファイル。
    """

    model_config = ConfigDict(frozen=True)

    revision: int = 0


class StorageFinalizationSample(StorageFolders):
    """ 確定範囲とRepositoryによる読み書きを、同じ見本データで確認する。
    """

    def __init__(self, storage: Storage):
        super().__init__(storage, root_name="A工事")
        root = storage.root
        group = root / "データグループ1"
        self._directories = (root, group, group / "データ1", root / "データグループ2")
        self._results = ObjectRepository(model=FinalizationDemoResult, base_directory=root, lock_timeout_seconds=0)
        self._created = 0

        # 各階層に確認用の既存ファイルを置く。上書きと、まだ存在しないファイルの作成を別々に試せる。
        for directory in self._directories:
            self._results.save(directory / "結果.json", FinalizationDemoResult())

    @property
    def directories(self) -> tuple[Path, ...]:
        return self._directories

    def read_result(self, directory: Path) -> int:
        return self._results.load(directory / "結果.json").revision

    def overwrite_result(self, directory: Path) -> int:
        # 別の作業窓口として編集権を取る。取得できた場合だけ現在の値を読み直して保存する。
        with self._storage.edit(directory) as handle:
            revision = self.read_result(directory) + 1
            self._writer(handle).save(directory / "結果.json", FinalizationDemoResult(revision=revision), overwrite=True)
            return revision

    def create_result(self, directory: Path) -> Path:
        # 未作成の親フォルダも含めて試し、確定時には作成前に拒否されることを確認できる。
        candidate = self._created + 1
        path = directory / "追加データ" / f"新規-{candidate}.json"
        with self._storage.edit(directory) as handle:
            self._writer(handle).save(path, FinalizationDemoResult())
        self._created = candidate
        return path

    def _writer(self, handle: EditHandle) -> ObjectRepository[FinalizationDemoResult]:
        # 実際のアプリと同じく、置換直前にも取得した編集権を確認する。
        return ObjectRepository(
            model=FinalizationDemoResult,
            base_directory=self.root,
            lock_timeout_seconds=0,
            commit_guard=handle.commit_guard,
        )


def prepare_dashboard_folders(root: Path, stack: ExitStack) -> StorageFinalizationSample:
    """ 確定済みと編集中を、実際のStorageで比較できる見本を作る。
    """
    storage = Storage.initialize(root)
    sample = StorageFinalizationSample(storage)
    _, editing, _, finalized = sample.directories
    stack.enter_context(storage.edit(editing))
    storage.finalize(finalized)
    return sample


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
        self._finalization = StorageFinalizationSample(self._storage)

        # ファイル用ガードと編集権は寿命が独立する。保存確定だけは編集権の内側で保持する。
        self._file = ExitStack()
        self._edit = ExitStack()
        self._commit = ExitStack()
        self._file_held = False
        self._handle: EditHandle | None = None
        self._committing = False

    @property
    def root(self) -> Path:
        return self._storage.root

    @property
    def finalization(self) -> StorageFinalizationSample:
        return self._finalization

    @property
    def file_held(self) -> bool:
        return self._file_held

    @property
    def editing(self) -> bool:
        return self._handle is not None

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
        with Storage.discover(self._target.parent).file_guard(self._target, timeout=0, purpose="read", read_only=True):
            pass

    def write_direct(self):
        """ データ本体への直接操作が管理用ガードを通らないことを示す。
        """
        with self._target.open("a", encoding="utf-8") as stream:
            stream.write("Pathで直接追記しました\n")

    def start_edit(self):
        """ フォルダの所有者登録を作り、次のボタン操作まで残す。
        """
        self._handle = self._edit.enter_context(self._storage.edit(self._target.parent))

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
        if self._handle is None:
            raise ValueError("先にフォルダの編集権を取得してください")
        self._commit.enter_context(self._handle.commit_guard(self._target))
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
            self._handle = None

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
