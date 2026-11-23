""" グループの編集権を保持し、データ保存後にinfo・進捗を反映するサンプル。
"""
from __future__ import annotations

from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict
from portalocker.exceptions import LockException

from DataManager.application_settings import ApplicationSettings
from DataManager.errors import SerializationError
from DataManager.management_files import DatasetInfo, GroupInfo, GroupProgress, ManagementFiles, Operation, ProgressEntry, ProgressStatus
from DataManager.preparation.session import PreparationSession
from DataManager.storage import EditSession, Storage
from UseCase.batch_preparation import BatchPreparationResult, BatchPreparationUseCase


class GroupOperationResult(BaseModel):
    """ データ処理の成否と管理情報の反映成否を、画面で別々に扱うための結果。
    """

    model_config = ConfigDict(frozen=True)

    directory: Path
    status: Literal["processed", "skipped", "failed"]
    saved_files: tuple[str, ...] = ()
    reason: str | None = None
    info_updated: bool = False
    management_error: str | None = None


class DataGroupUseCase:
    """ 一グループの作業を統括する。Sessionは対象別、Filesと編集権はグループで共用する。

    同じグループを扱う画面はopenを入口にする。Storage.edit自体の親子判定は変更しない。
    """

    def __init__(self, settings: ApplicationSettings, editing: EditSession):
        """ openで取得した権利へ、加工・解析の窓口と管理Filesを結び付ける。
        """
        self._editing = editing
        self._data_directory = settings.datasets_directory.resolve()
        self._batch = BatchPreparationUseCase(settings, edit_session=editing)
        self._management = ManagementFiles(editing.directory / "management", commit_guard=editing.commit_guard)

    @classmethod
    @contextmanager
    def open(cls,
        directory: Path,
        settings: ApplicationSettings,
        *,
        force: bool = False,
    ) -> Generator[DataGroupUseCase, None, None]:
        """ グループを開いてから閉じるまで編集権を保持する。配下の対象ごとには解放しない。
        """
        directory = directory.resolve()
        data = settings.datasets_directory.resolve()
        management = (directory / "management").resolve()
        if (
            data == directory or not data.is_relative_to(directory)
            or not management.is_relative_to(directory)
            or data.is_relative_to(management) or management.is_relative_to(data)
        ):
            raise ValueError("データと管理のディレクトリは、グループ内の別々の場所にしてください")

        # yieldまでが準備。呼出元のwith内では、同じグループの権利を使い続ける。
        storage = Storage.discover(directory)
        with storage.edit(directory, force=force) as editing:
            yield cls(settings, editing)
        # 正常・取消・通常例外でwithを抜けると、このグループの編集権だけを解放する。

    @property
    def sessions(self) -> tuple[PreparationSession, ...]:
        return self._batch.sessions

    @property
    def selected(self) -> tuple[Path, ...]:
        return self._batch.selected

    def load(self, directories: Sequence[Path]):
        """ グループの編集権を保持したまま対象一覧を読む。
        """
        self._editing.check()
        self._batch.load(directories)

    def select(self, where: Callable[[PreparationSession], bool]) -> tuple[Path, ...]:
        """ 読込済みの属性で対象を選ぶ。加工・解析で別の条件を指定できる。
        """
        self._editing.check()
        return self._batch.select(where)

    def process(self, directory: Path) -> GroupOperationResult:
        """ 加工・差分保存を終えてから、保存済みデータをinfoへ反映する。
        """
        return self._run(directory, "processing", self._batch.process)

    def analyze(self, directory: Path) -> GroupOperationResult:
        """ 解析の保存後も、加工と同じ管理情報の反映手順を使う。
        """
        return self._run(directory, "analysis", self._batch.analyze)

    def _target(self, directory: Path) -> Path:
        """ 対象パスをデータ領域内へ限定し、管理ファイルを処理対象にしない。
        """
        target = (self._data_directory / directory).resolve()
        if target == self._data_directory or not target.is_relative_to(self._data_directory):
            raise ValueError("対象はグループのデータディレクトリ配下に指定してください")
        return target

    def _run(self,
        directory: Path,
        operation: Operation,
        execute: Callable[[Path], BatchPreparationResult],
    ) -> GroupOperationResult:
        """ 進捗開始 → データ処理 → 保存済み値の反映を、この順序で実行する。
        """
        self._editing.check()
        target = self._target(directory)
        if target not in self.selected:
            raise ValueError("選択した対象だけを処理できます")
        key = target.relative_to(self._data_directory).as_posix()

        # 1. 進捗を記録できたら処理を開始する。この時点ではinfoは変更しない。
        self._management.update_progress(key, ProgressEntry(operation=operation, status="running"))

        # 2. Batchは取得済みのグループ権利を使って、再読・計算・差分保存を行う。
        result = execute(target)
        self._editing.check()
        info_updated = False
        reflection_error = None

        # 3. 処理に成功した場合だけ再読し、編集途中のSessionをinfoへ流さない。
        # infoが失敗してもデータ保存は巻き戻さず、後からrefresh_infoで再反映できる。
        if result.status == "processed":
            try:
                saved = self._batch.refresh(target)
                self._management.update_info(key, saved)
                info_updated = True
            except (OSError, SerializationError, ValueError, LockException) as error:
                reflection_error = str(error)

        # 4. データ保存とinfo反映を分けて記録する。反映待ちを加工失敗とは扱わない。
        status: ProgressStatus = "info_pending" if result.status == "processed" and not info_updated else result.status
        progress_error = None
        try:
            self._management.update_progress(
                key,
                ProgressEntry(
                    operation=operation,
                    status=status,
                    saved_files=result.saved_files,
                    reason=reflection_error or result.reason,
                ),
            )
        except (OSError, SerializationError, ValueError, LockException) as error:
            progress_error = str(error)

        errors = [message for message in (reflection_error, progress_error) if message]
        return GroupOperationResult(
            directory=target,
            status=result.status,
            saved_files=result.saved_files,
            reason=result.reason,
            info_updated=info_updated,
            management_error="; ".join(errors) or None,
        )

    def refresh_info(self, directory: Path) -> DatasetInfo:
        """ 再加工せず保存済みデータからinfoを更新する。画面の更新ボタンへ接続できる。
        """
        self._editing.check()
        target = self._target(directory)
        key = target.relative_to(self._data_directory).as_posix()
        saved = self._batch.refresh(target)
        entry = self._management.update_info(key, saved)
        self._management.finish_refresh(key)
        return entry

    def load_info(self) -> GroupInfo:
        self._editing.check()
        return self._management.load_info()

    def load_progress(self) -> GroupProgress:
        self._editing.check()
        return self._management.load_progress()
