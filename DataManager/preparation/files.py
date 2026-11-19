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

    基準フォルダ内の対象をloadへ渡せるため、一覧用UseCaseは一つのFilesを共用できる。
    読込結果は保持せず、編集権は保存ごとに受け取るか、従来どおり構築時に固定する。
    """

    def __init__(self, directory: Path, *, commit_guard: CommitGuard | None = None):
        """ 基準フォルダと、ファイルごとのモデル・版変換の担当を固定する。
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

    def _path(self, name: str, *, directory: Path | None = None) -> Path:
        """ 一式の範囲を固定し、リンク経由でフォルダ外を参照しない。
        """
        target = self._resolve_directory(directory)
        path = resolve_file_path(target, name)
        if not path.is_relative_to(target):
            raise ValueError("前準備フォルダ外のファイルは参照できません")
        return path

    def _resolve_directory(self, directory: Path | None) -> Path:
        """ 対象は呼出ごとに確定し、共有Filesの現在地を書き換えない。
        """
        target = self._directory if directory is None else resolve_file_path(self._directory, directory)
        if not target.is_relative_to(self._directory):
            raise ValueError("対象は基準フォルダ内に指定してください")
        return target

    def load(self, directory: Path | None = None, *, default_settings: Settings) -> PreparationSession:
        """ 必須入力を読み、ない設定だけを初期化する。ファイルはまだ作らない。
        """
        # 一対象用は引数省略、一覧用は対象パスを渡す。同じRepositoryをそのまま使う。
        directory = self._resolve_directory(directory)

        # 加工前の入力は必須。ここで読めなければ、新規の空データで処理を続けない。
        readings = self._readings.load(self._path("readings.csv", directory=directory))

        # 設定と加工結果は不在を許容する。存在するファイルの破損等は、そのままエラーにする。
        settings = _read_optional(
            lambda: self._settings.load(self._path("settings.yaml", directory=directory)),
        )
        measurements = _read_optional(
            lambda: self._measurements.load(self._path("measurements.jsonl", directory=directory)),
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
            directory=directory,
            settings=settings.settings,
            retained_values=settings.retained_values,
            readings=readings,
            measurements=measurements,
        )

    def save(self,
        session: PreparationSession,
        *,
        commit_guard: CommitGuard | None = None,
    ) -> tuple[str, ...]:
        """ Sessionの対象を再比較し、保存に成功したファイル名を返す。

        一覧用は保存ごとにcommit_guardを渡し、一対象用は構築時の指定を使える。
        """
        # 一覧用は対象の編集権を毎回受け取る。構築時の権利と混ぜて上書きしない。
        if commit_guard is not None and self._commit_guard is not None:
            raise ValueError("commit_guardは構築時か保存時の片方で指定してください")
        if commit_guard is None and self._commit_guard is None:
            raise RuntimeError("保存には編集中のcommit_guardが必要です")
        directory = self._resolve_directory(session.directory)
        if commit_guard is None and directory != self._directory:
            raise ValueError("別フォルダのSessionは保存できません")

        # 編集後の値を再検証し、Sessionからsettings.yamlへ保存する部分を取り出す。
        current = PreparationSession.model_validate(session.model_dump(mode="python"))
        settings = SettingsDocument(
            settings=current.settings,
            retained_values=current.retained_values,
        )

        # 比較の基準はキャッシュではなく、今ファイルへ保存されている値から取り直す。
        # すべての読込を済ませてから保存へ進み、読取エラーで一部だけ書き始めないようにする。
        saved_readings = self._readings.load(self._path("readings.csv", directory=directory))
        saved_settings = _read_optional(
            lambda: self._settings.load(self._path("settings.yaml", directory=directory)),
        )
        saved_measurements = _read_optional(
            lambda: self._measurements.load(self._path("measurements.jsonl", directory=directory)),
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
            source = raw.load(self._path("settings.yaml", directory=directory))
            if source.get("version", 0) != encode_settings(settings)["version"]:
                raise ValueError("旧版の設定は上書きしません。現在版の作業用フォルダへ移して保存してください")

        # ここからファイル別に差分を保存し、成功した名前を順に記録する。
        # 各Repositoryが一時ファイルを完成させた後、commit_guardで権利を確認して置き換える。
        changed: list[str] = []

        # 設定がなければ初回保存、既存なら内容が変わった場合だけ上書きする。
        if saved_settings != settings:
            # 保存の権利は対象ごとに異なる。必要な書込窓口だけを、その権利で構成する。
            # Filesと一覧の読取Repositoryは作り直さず、編集中の対象も内部変数へ保持しない。
            settings_writer = self._settings if commit_guard is None else create_settings_repository(
                self._directory,
                commit_guard=commit_guard,
            )
            settings_writer.save(
                self._path("settings.yaml", directory=directory),
                settings,
                overwrite=saved_settings is not None,
            )
            changed.append("settings.yaml")

        # 入力行を手修正した場合だけ、作業用コピーのreadings.csvを更新する。
        if saved_readings != current.readings:
            readings_writer = self._readings if commit_guard is None else RowsRepository(
                model=RawReading,
                base_directory=self._directory,
                commit_guard=commit_guard,
            )
            readings_writer.save(
                self._path("readings.csv", directory=directory),
                current.readings,
                overwrite=True,
            )
            changed.append("readings.csv")

        # 未加工なら結果ファイルは作らない。加工済みなら、初回または変更時だけ保存する。
        if current.measurements is not None and saved_measurements != current.measurements:
            measurements_writer = self._measurements if commit_guard is None else RowsRepository(
                model=Measurement,
                base_directory=self._directory,
                commit_guard=commit_guard,
            )
            measurements_writer.save(
                self._path("measurements.jsonl", directory=directory),
                current.measurements,
                overwrite=saved_measurements is not None,
            )
            changed.append("measurements.jsonl")

        return tuple(changed)
