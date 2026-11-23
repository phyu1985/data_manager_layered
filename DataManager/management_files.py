""" グループのinfo・進捗を保存する。加工処理は持たず、保存済みSessionを要約する。
"""
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from DataManager.file_io import CommitGuard
from DataManager.preparation.session import PreparationSession
from DataManager.repositories import ObjectRepository

Operation = Literal["processing", "analysis"]
ProgressStatus = Literal["running", "processed", "skipped", "failed", "info_pending"]


class DatasetInfo(BaseModel):
    """ 保存済みデータから作り直せる一覧情報。解析入力の正本にはしない。
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    threshold: float
    gain: float
    has_measurements: bool
    measurement_count: int
    measurement_ids: tuple[str, ...]


class GroupInfo(BaseModel):
    """ info.jsonの例。対象別の集約値と、管理者が書くメモを区別して保持する。
    """

    model_config = ConfigDict(extra="forbid")

    version: Literal[1] = 1
    operator_note: str = ""
    datasets: dict[str, DatasetInfo] = Field(default_factory=dict[str, DatasetInfo])


class ProgressEntry(BaseModel):
    """ 一対象の最新状況。データ保存とinfo反映の成功を区別する。
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    operation: Operation
    status: ProgressStatus
    saved_files: tuple[str, ...] = ()
    reason: str | None = None


class GroupProgress(BaseModel):
    """ progress.jsonの例。試行の履歴ではなく、対象ごとの最新状況を持つ。
    """

    model_config = ConfigDict(extra="forbid")

    version: Literal[1] = 1
    datasets: dict[str, ProgressEntry] = Field(default_factory=dict[str, ProgressEntry])


class ManagementFiles:
    """ 管理ディレクトリの配置と対象別更新をまとめる。グループの編集権を前提とする。

    全入口が同じグループの編集権を取得するため、読込・変更・保存の間にも他の編集を入れない。
    取得済みの権利が強制引継ぎされた場合は、Repositoryの保存確定時に拒否する。
    """

    def __init__(self, directory: Path, *, commit_guard: CommitGuard):
        """ 同じグループの保存確定時検証を、infoと進捗の両方へ渡す。
        """
        self._info = ObjectRepository(model=GroupInfo, base_directory=directory, commit_guard=commit_guard)
        self._progress = ObjectRepository(model=GroupProgress, base_directory=directory, commit_guard=commit_guard)

    def load_info(self) -> GroupInfo:
        """ 未作成だけを初期値にする。壊れた管理ファイルは上書きせず通知する。
        """
        try:
            return self._info.load("info.json")
        except FileNotFoundError:
            return GroupInfo()

    def load_progress(self) -> GroupProgress:
        """ 進捗は呼出時に読み、別の対象の記録を保持する。
        """
        try:
            return self._progress.load("progress.json")
        except FileNotFoundError:
            return GroupProgress()

    def update_info(self, key: str, session: PreparationSession) -> DatasetInfo:
        """ 保存済みの一対象だけを反映し、他対象と管理者メモを残す。
        """
        measurements = session.measurements
        entry = DatasetInfo(
            threshold=session.settings.threshold,
            gain=session.settings.gain,
            has_measurements=measurements is not None,
            measurement_count=len(measurements) if measurements is not None else 0,
            measurement_ids=tuple(row.measurement_id for row in measurements) if measurements is not None else (),
        )

        # 最新ファイルを読み、同じキーを置き換える。再反映しても行を追加しない。
        info = self.load_info()
        info.datasets[key] = entry
        self._info.save("info.json", info, overwrite=True)
        return entry

    def update_progress(self, key: str, entry: ProgressEntry):
        """ 他対象の進捗を残し、今回の対象だけを更新する。
        """
        progress = self.load_progress()
        progress.datasets[key] = entry
        self._progress.save("progress.json", progress, overwrite=True)

    def finish_refresh(self, key: str):
        """ info反映待ちだった対象だけを完了へ戻す。加工失敗を成功に変更しない。
        """
        progress = self.load_progress()
        entry = progress.datasets.get(key)
        if entry is not None and entry.status == "info_pending":
            progress.datasets[key] = entry.model_copy(update={"status": "processed", "reason": None})
            self._progress.save("progress.json", progress, overwrite=True)
