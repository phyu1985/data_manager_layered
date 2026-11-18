""" 8種類のRepositoryを直接保持し、読込・対応付け・対象別保存をまとめる例。
"""
from collections.abc import Callable, Sequence
from contextlib import nullcontext
from pathlib import Path
from typing import Any

from DataManager import (
    ArrayDumpOptions, BinaryRepository, NpzArraySerializer, ObjectRepository, RowsRepository,
    VersionConverter, VersionedObjectRepository,
)
from DataManager.file_io import CommitGuard
from DataManager.serializers.arrays import ArrayValue
from examples.analysis_bundle.models import (
    Annotation, Calibration, History, Layout, Presets, Result, Segment, Settings, Structure,
)


def upcast_settings(value: dict[str, Any]) -> dict[str, Any]:
    """ 架空の旧キーlimitを現在のthresholdへ移す。
    """
    return {"threshold": value["limit"], "gain": value["gain"], "sample_rate": value["sample_rate"]}


def downcast_settings(value: dict[str, Any]) -> dict[str, Any]:
    """ 現在モデルの値を架空の旧キーへ戻す。
    """
    return {"limit": value["threshold"], "gain": value["gain"], "sample_rate": value["sample_rate"]}


def assemble_presets(
    signal: ArrayValue,
    settings: Settings,
    structure: Structure,
    segments: list[Segment],
    calibration: Calibration,
    annotations: list[Annotation],
    results: list[Result],
    history: list[History],
) -> Presets:
    """ 解析で使う値の出所を、一か所で明示する。
    """
    return Presets(
        signal=signal,
        threshold=settings.threshold,
        gain=settings.gain,
        sample_rate=settings.sample_rate,
        channel_names=structure.channel_names,
        channel_positions=structure.channel_positions,
        segments=segments,
        offset=calibration.offset,
        scale=calibration.scale,
        annotations=annotations,
        results=results,
        history=history,
    )


class AnalysisFiles:
    """ Repository8個と配置を保持する。保存済みモデルやFileServiceは保持しない。
    """

    def __init__(self,
        directory: Path,
        *,
        layout: Layout | None = None,
        commit_guard: CommitGuard | None = None,
        read_only: bool = False,
    ):
        self._directory = directory.resolve()
        self._layout = layout or Layout()
        self._guard = commit_guard
        self._read_only = read_only
        options = ArrayDumpOptions(compression="deflate" if self._layout.compress_signal else "none")
        self._signal = BinaryRepository(
            base_directory=directory,
            serializers_by_extension={".npz": NpzArraySerializer(dump_options=options)},
            commit_guard=commit_guard,
        )
        self._settings = VersionedObjectRepository.for_model(
            repository=ObjectRepository(model=dict, base_directory=directory, commit_guard=commit_guard),
            converter=VersionConverter(current_version=1, upcasts={0: upcast_settings}, downcasts={1: downcast_settings}),
            model=Settings,
            target_version=self._layout.settings_version,
        )
        self._structure = ObjectRepository(model=Structure, base_directory=directory, commit_guard=commit_guard)
        self._segments = RowsRepository(model=Segment, base_directory=directory, commit_guard=commit_guard)
        self._calibration = ObjectRepository(model=Calibration, base_directory=directory, commit_guard=commit_guard)
        self._annotations = RowsRepository(model=Annotation, base_directory=directory, commit_guard=commit_guard)
        self._results = RowsRepository(model=Result, base_directory=directory, commit_guard=commit_guard)
        self._history = RowsRepository(model=History, base_directory=directory, commit_guard=commit_guard)

    def _writable(self):
        if self._read_only:
            raise PermissionError("移行元の決定版は更新しません")

    def load(self) -> Presets:
        """ ファイルごとの形式と版を解消し、解析用の値へ対応付ける。
        """
        return assemble_presets(
            signal=self._signal.load(self._layout.signal),
            settings=self._settings.load(self._layout.settings),
            structure=self._structure.load(self._layout.structure),
            segments=self._segments.load(self._layout.segments),
            calibration=self._calibration.load(self._layout.calibration),
            annotations=self._annotations.load(self._layout.annotations),
            results=self._results.load(self._layout.results),
            history=self._history.load(self._layout.history),
        )

    def save_signal(self,
        signal: ArrayValue,
        *,
        overwrite: bool = False,
    ):
        self._writable()
        self._signal.save(self._layout.signal, signal, overwrite=overwrite)

    def save_settings(self,
        presets: Presets,
        *,
        overwrite: bool = False,
    ):
        self._writable()
        model = Settings.model_validate(presets, from_attributes=True)
        self._settings.save(self._layout.settings, model, overwrite=overwrite)

    def save_structure(self,
        presets: Presets,
        *,
        overwrite: bool = False,
    ):
        self._writable()
        self._structure.save(
            self._layout.structure,
            Structure.model_validate(presets, from_attributes=True),
            overwrite=overwrite,
        )

    def save_segments(self,
        segments: Sequence[Segment],
        *,
        overwrite: bool = False,
    ):
        self._writable()
        self._segments.save(self._layout.segments, segments, overwrite=overwrite)

    def save_calibration(self,
        presets: Presets,
        *,
        overwrite: bool = False,
    ):
        self._writable()
        self._calibration.save(
            self._layout.calibration,
            Calibration.model_validate(presets, from_attributes=True),
            overwrite=overwrite,
        )

    def save_annotations(self,
        annotations: Sequence[Annotation],
        *,
        overwrite: bool = False,
    ):
        self._writable()
        self._annotations.save(self._layout.annotations, annotations, overwrite=overwrite)

    def save_results(self,
        results: Sequence[Result],
        *,
        overwrite: bool = False,
    ):
        self._writable()
        self._results.save(self._layout.results, results, overwrite=overwrite)

    def save_history(self,
        history: Sequence[History],
        *,
        overwrite: bool = False,
    ):
        self._writable()
        self._history.save(self._layout.history, history, overwrite=overwrite)

    def save_initial(self,
        presets: Presets,
    ):
        """ 初回だけ一式を揃える。呼出側が編集権を保持し、失敗時も同じ権利で後始末する。
        """
        self._writable()
        targets = [self._directory / name for name in self._layout.files]
        if any(path.exists() or path.is_symlink() for path in targets):
            raise FileExistsError("初回保存先に既存データがあります")
        steps: tuple[tuple[str, Callable[[], None]], ...] = (
            (self._layout.signal, lambda: self.save_signal(presets.signal)),
            (self._layout.settings, lambda: self.save_settings(presets)),
            (self._layout.structure, lambda: self.save_structure(presets)),
            (self._layout.segments, lambda: self.save_segments(presets.segments)),
            (self._layout.calibration, lambda: self.save_calibration(presets)),
            (self._layout.annotations, lambda: self.save_annotations(presets.annotations)),
            (self._layout.results, lambda: self.save_results(presets.results)),
            (self._layout.history, lambda: self.save_history(presets.history)),
        )
        attempted: list[Path] = []
        try:
            for name, save in steps:
                attempted.append(self._directory / name)
                save()
        except BaseException as error:
            failures: list[Exception] = []
            for path in reversed(attempted):
                try:
                    if not path.resolve().is_relative_to(self._directory):
                        raise ValueError("保存先外は削除しません")
                    with self._guard(path) if self._guard is not None else nullcontext():
                        path.unlink(missing_ok=True)
                except Exception as cleanup_error:
                    failures.append(cleanup_error)
            if failures:
                raise BaseExceptionGroup("初回保存と後始末に失敗しました", [error, *failures]) from None
            raise
