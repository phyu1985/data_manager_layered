""" 保存一式の配置と、Repositoryの構築をまとめる。システム名では版分けしない。
"""
from dataclasses import dataclass
from pathlib import Path

from DataManager.errors import ConfigurationError
from DataManager.file_io import CommitGuard
from DataManager.repositories import RowsRepository
from DataManager.settings_versions import SettingsDocument, create_settings_repository
from DataManager.versioning import VersionedObjectRepository
from Domain.models import Measurement


@dataclass(frozen=True)
class AnalysisLayout:
    """ ファイル名・相対配置・設定の出力版。ファイル内部の版は各Repositoryが読む。
    """

    name: str = "current"
    settings: str = "settings.yaml"
    measurements: str = "measurements.jsonl"
    settings_version: int | None = None

    def __post_init__(self):
        """ 保存先から外れる配置と、同じファイルへの重複割当を拒否する。
        """
        paths = (Path(self.settings), Path(self.measurements))
        invalid_path = any(
            not str(path).strip() or path == Path(".") or path.is_absolute() or ".." in path.parts
            for path in paths
        )
        if not self.name.strip() or invalid_path:
            raise ConfigurationError("配置には非空の名前と、保存先内の相対ファイル名が必要です")
        if str(paths[0]).casefold() == str(paths[1]).casefold():
            raise ConfigurationError("設定と測定には別々のファイルを指定してください")

    @property
    def files(self) -> tuple[str, str]:
        """ 初回保存・候補選択で必要なファイルを、配置と同じ定義から返す。
        """
        return self.settings, self.measurements


def create_analysis_repositories(
    directory: Path,
    layout: AnalysisLayout,
    *,
    commit_guard: CommitGuard | None = None,
) -> tuple[VersionedObjectRepository[SettingsDocument], RowsRepository[Measurement]]:
    """ 形式・モデル・版の構成を一度だけ組み立てる。ファイルはまだ開かない。
    """
    # 配置の違いと保存版はここで接続し、加工・解析の処理へファイル別の分岐を持ち込まない。
    settings = create_settings_repository(directory, commit_guard=commit_guard).for_version(layout.settings_version)
    measurements = RowsRepository(model=Measurement, base_directory=directory, commit_guard=commit_guard)
    return settings, measurements
