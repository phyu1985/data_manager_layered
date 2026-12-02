""" 設定・測定ファイルと、処理用モデルの対応付けをまとめる。
"""
from contextlib import nullcontext
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from DataManager.analysis_layout import AnalysisLayout, create_analysis_repositories
from DataManager.file_io import CommitGuard, resolve_file_path
from DataManager.read_only_inputs import guard_path_change, register_read_only_input
from DataManager.storage import Storage
from Domain.models import AnalysisPresets, Settings
from DataManager.settings_versions import SettingsDocument


class AnalysisDocument(BaseModel):
    """ 編集値と旧形式の維持項目をまとめ、維持項目を計算処理から分離する。
    """

    model_config = ConfigDict(extra="forbid")

    presets: AnalysisPresets
    retained_values: dict[str, Any]


class AnalysisFiles:
    """ 設定・測定とPresetsを対応付け、単体の入出力はRepositoryへ委譲する。

    呼出元が編集権を取得し、保存時の権限検証をcommit_guardで渡す。
    """

    def __init__(self,
        directory: Path,
        *,
        layout: AnalysisLayout | None = None,
        commit_guard: CommitGuard | None = None,
        read_only: bool = False,
    ):
        """ 保存構成を固定し、必要なRepositoryだけを保持する。
        """
        self._directory = directory.resolve()
        self._layout = layout or AnalysisLayout()
        self._commit_guard = commit_guard
        self._read_only = read_only

        # ファイル名や形式の違いは構築時に決め、通常の読み書きには分岐を持ち込まない。
        self._settings, self._measurements = create_analysis_repositories(
            self._directory,
            self._layout,
            commit_guard=commit_guard,
        )

    def _require_writable(self):
        """ 移行元として開いた決定版フォルダへの書込を拒否する。
        """
        if self._read_only:
            raise PermissionError("読取専用で開いた解析フォルダです。別の保存先を作成してください")

    def _path(self, name: str) -> Path:
        """ 配置を実際のパスへ解決し、リンク経由の保存先外参照も拒否する。
        """
        path = resolve_file_path(self._directory, name)
        if not path.is_relative_to(self._directory):
            raise ValueError("解析フォルダ外の配置は使用できません")
        return path

    def exists(self) -> bool:
        """ 解析対象の候補として、必要なファイルが揃っているかを確認する。

        値の妥当性や編集中かどうかは、選択後の読み込み時に確認する。
        """
        return self.exists_at(self._directory, layout=self._layout)

    @classmethod
    def exists_at(cls, directory: Path, *, layout: AnalysisLayout | None = None) -> bool:
        """ 候補列挙は編集権やRepositoryを構成せず、保存一式の有無だけを見る。
        """
        selected = layout or AnalysisLayout()
        root = directory.resolve()

        # 候補の列挙ではファイルを開かず、一式の配置と保存領域内に収まることだけを確かめる。
        paths = [(root / name).resolve() for name in selected.files]
        return all(path.is_relative_to(root) and path.is_file() for path in paths)

    def load(self) -> AnalysisDocument:
        """ 保存済みの一式を読み、現在の解析用Presetsへ組み直す。
        """
        # ファイルごとの版・文法をRepositoryで解消し、処理に必要な値だけを集める。
        document = self._settings.load(self._path(self._layout.settings))
        settings = document.settings
        measurements = self._measurements.load(self._path(self._layout.measurements))

        # どの設定値を解析で使うかをここで列挙し、各解析メソッドへ分散させない。
        presets = AnalysisPresets(
            threshold=settings.threshold,
            gain=settings.gain,
            measurements=measurements,
            generate_output=settings.generate_output,
        )
        # 処理用の値と、保存時に引き継ぐ維持項目を一組にして返す。
        return AnalysisDocument(presets=presets, retained_values=dict(document.retained_values))

    @staticmethod
    def _settings_document(presets: AnalysisPresets, retained_values: dict[str, Any]) -> SettingsDocument:
        """ 処理用Presetsから保存する設定だけを明示し、対応付けを一か所へ置く。
        """
        # 同名の業務項目だけを取り出す。Presets全体の配列や表を辞書化しない。
        return SettingsDocument(
            settings=Settings.model_validate(presets, from_attributes=True),
            retained_values=dict(retained_values),
        )

    def save_settings(self,
        presets: AnalysisPresets,
        retained_values: dict[str, Any],
        *,
        overwrite: bool = False,
    ):
        """ 現在版の設定を通常の保存先へ保存する。
        """
        self._require_writable()
        self._settings.save(
            self._path(self._layout.settings),
            self._settings_document(presets, retained_values),
            overwrite=overwrite,
        )

    def export_settings(self,
        path: str | Path,
        presets: AnalysisPresets,
        retained_values: dict[str, Any],
        *,
        target_version: int | None = None,
        overwrite: bool = False,
    ):
        """ 別の保存先へ出力する。現在の設定ファイルを旧版で置換しない。
        """
        self._require_writable()
        target = resolve_file_path(self._directory, path)
        if target == self._path(self._layout.settings):
            raise ValueError("別出力には通常のsettings.yamlと異なる保存先を指定してください")

        # 通常の保存先を保ったまま、指定した版へ変換して別ファイルに出力する。
        self._settings.for_version(target_version).save(
            target,
            self._settings_document(presets, retained_values),
            overwrite=overwrite,
        )

    def save_measurements(self, presets: AnalysisPresets, *, overwrite: bool = False):
        """ 測定行だけを書き換え、変更していない設定ファイルに触れない。
        """
        self._require_writable()
        self._measurements.save(self._path(self._layout.measurements), presets.measurements, overwrite=overwrite)

    def save_initial(self, presets: AnalysisPresets, retained_values: dict[str, Any]):
        """ 初回一式を保存し、失敗時は今回の新規データだけを削除する。
        """
        self._require_writable()
        # 初回保存の前に、一式の保存先がまだ使われていないか確認する。
        for target in (self._path(name) for name in self._layout.files):
            if target.exists() or target.is_symlink():
                raise FileExistsError(f"初回保存先に既存データがあります: {target}")

        # 初回だけ一式を揃える。失敗したら今回作成したファイルを対象に後始末する。
        attempted: list[Path] = []
        try:
            # 保存直後に例外が出ても対象を追跡できるよう、実行前に記録する。
            attempted.append(self._path(self._layout.settings))
            self.save_settings(presets, retained_values)
            attempted.append(self._path(self._layout.measurements))
            self.save_measurements(presets)
        except BaseException as error:
            cleanup_errors = self._remove_new_files(attempted)
            if cleanup_errors:
                raise BaseExceptionGroup("初回保存と後始末に失敗しました", [error, *cleanup_errors]) from None
            raise

    def _remove_new_files(self, paths: list[Path]) -> list[Exception]:
        """ データファイルだけを片付け、削除失敗も呼出元へ報告する。
        """
        errors: list[Exception] = []

        # 初回保存前に不存在を確認した対象だけを逆順で消す。
        # フォルダ全体や管理情報は削除しない。後始末も現在の編集権に従う。
        for path in reversed(paths):
            try:
                if not path.resolve().is_relative_to(self._directory):
                    raise ValueError(f"保存先外の削除を拒否しました: {path}")
                # 引継ぎ後に旧処理の後始末が新しい保存物を削除することも防ぐ。
                if not path.exists():
                    continue
                storage = Storage.find(path.parent)
                with guard_path_change(path):
                    with storage.write_guard(path) if storage is not None else nullcontext():
                        with self._commit_guard(path) if self._commit_guard is not None else nullcontext():
                            path.unlink(missing_ok=True)
            except Exception as error:
                error.add_note(f"削除できなかった保存先: {path}")
                errors.append(error)

        return errors


def open_analysis_folder(directory: Path, *, layout: AnalysisLayout | None = None) -> AnalysisFiles:
    """ 旧フォルダを移行元として読み取り専用で開く。配置を内容から推測しない。
    """
    # 必要なファイルがある入力だけを登録する。以降は別のRepositoryからの書込みも拒否する。
    files = AnalysisFiles(directory, layout=layout, read_only=True)
    if not files.exists():
        raise FileNotFoundError(f"指定した配置の解析ファイルが揃っていません: {directory}")
    register_read_only_input(directory)
    return files


def create_analysis_folder(
    directory: Path,
    *,
    layout: AnalysisLayout | None = None,
    commit_guard: CommitGuard | None = None,
) -> AnalysisFiles:
    """ まだ存在しない保存先の構成を作る。実ファイルはsave_initialで一式保存する。
    """
    if directory.exists() or directory.is_symlink():
        raise FileExistsError(directory)
    with guard_path_change(directory):
        return AnalysisFiles(directory, layout=layout, commit_guard=commit_guard)
