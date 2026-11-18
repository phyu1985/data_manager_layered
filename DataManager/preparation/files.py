""" 前準備フォルダの必須・補完可能・不在許容ファイルを、一つの入口で扱う。
"""
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

from DataManager.file_io import CommitGuard, resolve_file_path
from DataManager.preparation.session import PreparationSession
from DataManager.repositories import ObjectRepository, RowsRepository
from DataManager.settings_versions import SettingsDocument, create_settings_repository, encode_settings
from Domain.models import Measurement, Settings
from Domain.raw import RawReading

Value = TypeVar("Value")


def _read_optional(read: Callable[[], Value]) -> Value | None:
    """ 本体がない場合だけ不在を返す。破損・権限・版のエラーは呼出側へ伝える。
    """
    try:
        return read()
    except FileNotFoundError:
        return None


class PreparationFiles:
    """ フォルダ一式からSessionを作り、保存時はファイルを再読して変更分だけ保存する。

    読込結果は保持しない。編集権の寿命はUseCaseに任せ、保存確定時の検証だけ受け取る。
    """

    def __init__(self,
        directory: Path,
        *,
        commit_guard: CommitGuard | None = None,
    ):
        """ 対象フォルダと、ファイルごとのモデル・版変換の担当を固定する。
        """
        self._directory = directory.resolve()
        self._commit_guard = commit_guard

        # 設定は旧版から復元できるRepository、入力行と加工結果は型付きのRowsを使う。
        # ここでは構成だけを作り、実ファイルはload/saveで必要になった時点で開く。
        self._settings = create_settings_repository(
            self._directory,
            commit_guard=commit_guard,
        )
        self._readings = RowsRepository(
            model=RawReading,
            base_directory=self._directory,
            commit_guard=commit_guard,
        )
        self._measurements = RowsRepository(
            model=Measurement,
            base_directory=self._directory,
            commit_guard=commit_guard,
        )

    def _path(self,
        name: str,
    ) -> Path:
        """ 一式の範囲を固定し、リンク経由でフォルダ外を参照しない。
        """
        path = resolve_file_path(self._directory, name)
        if not path.is_relative_to(self._directory):
            raise ValueError("前準備フォルダ外のファイルは参照できません")
        return path

    def load(self,
        *,
        default_settings: Settings,
    ) -> PreparationSession:
        """ 必須入力を読み、ない設定だけを初期化する。ファイルはまだ作らない。
        """
        # 加工前の入力は必須。ここで読めなければ、新規の空データで処理を続けない。
        readings = self._readings.load(self._path("readings.csv"))

        # 設定と加工結果は不在を許容する。存在するファイルの破損等は、そのままエラーにする。
        settings = _read_optional(
            lambda: self._settings.load(self._path("settings.yaml")),
        )
        measurements = _read_optional(
            lambda: self._measurements.load(self._path("measurements.jsonl")),
        )

        # ない設定だけをアプリの初期値で補う。コピーにより、編集が共通設定へ戻ることを防ぐ。
        if settings is None:
            settings = SettingsDocument(
                settings=default_settings.model_copy(deep=True),
                retained_values={},
            )

        # ファイル別の値を、一つの編集用Sessionへ集めて返す。
        # 加工結果の不在はNoneのまま持ち、作成済みの空一覧とは区別する。
        return PreparationSession(
            directory=self._directory,
            settings=settings.settings,
            retained_values=settings.retained_values,
            readings=readings,
            measurements=measurements,
        )

    def save(self,
        session: PreparationSession,
    ) -> tuple[str, ...]:
        """ 編集権を持つ呼出元の要求で再比較し、保存に成功したファイル名を返す。
        """
        # 読取専用のFilesや、別フォルダから来たSessionで保存を始めない。
        if self._commit_guard is None:
            raise RuntimeError("保存には編集中のcommit_guardが必要です")
        if session.directory.resolve() != self._directory:
            raise ValueError("別フォルダのSessionは保存できません")

        # 編集後の値を再検証し、Sessionからsettings.yamlへ保存する部分を取り出す。
        current = PreparationSession.model_validate(session.model_dump(mode="python"))
        settings = SettingsDocument(
            settings=current.settings,
            retained_values=current.retained_values,
        )

        # 比較の基準はキャッシュではなく、今ファイルへ保存されている値から取り直す。
        # すべての読込を済ませてから保存へ進み、読取エラーで一部だけ書き始めないようにする。
        saved_readings = self._readings.load(self._path("readings.csv"))
        saved_settings = _read_optional(
            lambda: self._settings.load(self._path("settings.yaml")),
        )
        saved_measurements = _read_optional(
            lambda: self._measurements.load(self._path("measurements.jsonl")),
        )

        # Noneは未作成の意味。既存結果をSessionから消す操作を、ファイル削除へ読み替えない。
        if current.measurements is None and saved_measurements is not None:
            raise ValueError("保存済みの加工結果をNoneで削除することはできません")

        # 復元値が同じでも保存形式の版は別問題。変更がある既存設定は、元の版も確認する。
        # 旧版の決定版を、現在版の設定として同じパスへ上書きすることは認めない。
        if saved_settings is not None and saved_settings != settings:
            raw = ObjectRepository[dict[str, Any]](
                model=dict,
                base_directory=self._directory,
            )
            source = raw.load(self._path("settings.yaml"))
            if source.get("version", 0) != encode_settings(settings)["version"]:
                raise ValueError("旧版の設定は上書きしません。現在版の作業用フォルダへ移して保存してください")

        # ここからファイル別に差分を保存し、成功した名前を順に記録する。
        # 各Repositoryが一時ファイルを完成させた後、commit_guardで権利を確認して置き換える。
        changed: list[str] = []

        # 設定がなければ初回保存、既存なら内容が変わった場合だけ上書きする。
        if saved_settings != settings:
            self._settings.save(
                self._path("settings.yaml"),
                settings,
                overwrite=saved_settings is not None,
            )
            changed.append("settings.yaml")

        # 入力行を手修正した場合だけ、作業用コピーのreadings.csvを更新する。
        if saved_readings != current.readings:
            self._readings.save(
                self._path("readings.csv"),
                current.readings,
                overwrite=True,
            )
            changed.append("readings.csv")

        # 未加工なら結果ファイルは作らない。加工済みなら、初回または変更時だけ保存する。
        if current.measurements is not None and saved_measurements != current.measurements:
            self._measurements.save(
                self._path("measurements.jsonl"),
                current.measurements,
                overwrite=saved_measurements is not None,
            )
            changed.append("measurements.jsonl")

        return tuple(changed)
