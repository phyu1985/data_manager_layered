""" 保存モデルと、解析で使う平坦なPresets。実運用の内部項目を表すものではない。
"""
from dataclasses import dataclass
from pathlib import Path
from pydantic import BaseModel, ConfigDict
from DataManager.serializers.arrays import ArrayValue


class Settings(BaseModel):
    threshold: float
    gain: float
    sample_rate: float


class Structure(BaseModel):
    channel_names: list[str]
    channel_positions: list[float]


class Segment(BaseModel):
    start: int
    stop: int


class Calibration(BaseModel):
    offset: float
    scale: float


class Annotation(BaseModel):
    sample: int
    text: str


class Result(BaseModel):
    index: int
    score: float


class History(BaseModel):
    run: int
    label: str


class Presets(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    # 配列、設定、構造、補正の値を処理用に集める。個々の保存先はこのモデルへ持ち込まない。
    signal: ArrayValue
    threshold: float
    gain: float
    sample_rate: float
    channel_names: list[str]
    channel_positions: list[float]
    segments: list[Segment]
    offset: float
    scale: float
    annotations: list[Annotation]
    results: list[Result]
    history: list[History]


@dataclass(frozen=True)
class Layout:
    """ ファイル名と出力方針。アプリ名・アプリの版とは独立に選ぶ。
    """

    signal: str = "signal.npz"
    settings: str = "settings.yaml"
    structure: str = "structure.json"
    segments: str = "segments.jsonl"
    calibration: str = "calibration.yaml"
    annotations: str = "annotations.jsonl"
    results: str = "results.jsonl"
    history: str = "history.jsonl"
    settings_version: int | None = None
    compress_signal: bool = True

    def __post_init__(self):
        """ コピーして拡張する場合も、保存先外や重複した配置を使わない。
        """
        # 保存先外への参照と、二種類のデータが同じファイル名を使う配置を生成時に拒否する。
        paths = [Path(name) for name in self.files]
        if any(path.is_absolute() or ".." in path.parts or path == Path(".") for path in paths):
            raise ValueError("保存先内の相対ファイル名を指定してください")
        if len({str(path).casefold() for path in paths}) != len(paths):
            raise ValueError("8種類にはそれぞれ異なるファイルを指定してください")

    @property
    def files(self) -> tuple[str, ...]:
        return (
            self.signal,
            self.settings,
            self.structure,
            self.segments,
            self.calibration,
            self.annotations,
            self.results,
            self.history,
        )
