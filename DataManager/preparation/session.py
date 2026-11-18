""" 前準備から加工・解析へ引き継ぐ編集データ。処理や編集権は持たない。
"""
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from Domain.models import Measurement, Settings
from Domain.raw import RawReading


class PreparationSession(BaseModel):
    """ 複数ファイルから組み立てる作業データ。保存対象はFilesが明示する。

    measurements=Noneは未加工、空のlistは作成済みの0件を表す。
    比較用の基準値、Repository、画面の進行状態、編集権は保持しない。
    """

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    # 今回開いた作業フォルダ。編集途中の変更による別フォルダへの誤保存を防ぐ。
    directory: Path = Field(frozen=True)

    # settings.yamlとreadings.csvから復元した、編集対象の値。
    settings: Settings
    readings: list[RawReading]

    # 加工後に反映され、measurements.jsonlへ保存される結果。未作成はNoneで保持する。
    measurements: list[Measurement] | None = None

    # 解析では使わず、設定の旧版互換のためにsettings.yamlへ戻す値。
    retained_values: dict[str, Any] = Field(default_factory=dict[str, Any])
