""" 解析セッションのGUI例に渡す架空データと計算・保存の手順。
"""
from pathlib import Path

from portalocker.exceptions import LockException
from pydantic import BaseModel

from DataManager.application_settings import ApplicationSettings
from DataManager.storage import EditRevokedError, Storage
from Domain.analysis import analyze_readings
from Domain.models import AnalysisPresets, Measurement, Settings
from Domain.results import AnalysisResult
from UseCase.analysis import AnalysisWorkspace, apply_analysis_result
from UseCase.application_context import AppContext

_WORK_ERRORS = (OSError, ValueError, LockException, EditRevokedError)


class AnalysisSession(BaseModel):
    """ 二つの画面が参照する編集中の値と、確認画面に渡す解析結果。
    """

    presets: AnalysisPresets
    result: AnalysisResult | None = None


class DemoContext(AppContext):
    """ 実行例のAppContextに、現在の解析作業を一件だけ追加する。
    """

    analysis: AnalysisSession | None = None


class CalculateAnalysis:
    """ 解析画面の操作を受け、現在の入力から確認順を計算する。
    """

    def run(self, presets: AnalysisPresets) -> AnalysisResult:
        return analyze_readings(presets)


class SaveReview:
    """ 確認順を編集値へ反映し、測定行の保存を作業中のWorkspaceへ委ねる。
    """

    def run(self, workspace: AnalysisWorkspace, presets: AnalysisPresets, result: AnalysisResult):
        # 元の順序を取っておき、保存に失敗したら同じ解析結果で再試行できるよう戻す。
        original_rows = presets.measurements
        apply_analysis_result(presets, result)
        try:
            workspace.save_measurements(presets, overwrite=True)
        except _WORK_ERRORS:
            presets.measurements = original_rows
            raise


def prepare(root: Path) -> tuple[DemoContext, AnalysisWorkspace]:
    """ 新規フォルダに架空の測定行を作り、画面が共有するContextとWorkspaceを返す。
    """
    # 実データへ保存しないよう、実行例専用の領域で初期データを一度だけ保存する。
    root = root.resolve()
    if Storage.find(root.parent) is not None:
        raise ValueError("既存の保存領域の外にある新規フォルダを指定してください")
    root.mkdir(parents=True, exist_ok=False)
    Storage.initialize(root)
    workspace = AnalysisWorkspace(root / "analysis")
    workspace.save_initial(
        AnalysisPresets(
            threshold=10,
            gain=1,
            measurements=[
                Measurement(measurement_id="A", value=30),
                Measurement(measurement_id="B", value=12),
                Measurement(measurement_id="C", value=4),
            ],
        ),
    )

    # 設定と未開始の作業状態をまとめ、二つのページへ同じContextを渡せるようにする。
    settings = ApplicationSettings(
        accounts_directory=root / "accounts",
        datasets_directory=root,
        default_settings=Settings(threshold=10),
    )
    return DemoContext(settings=settings), workspace
