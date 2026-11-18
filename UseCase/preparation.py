""" Sessionから処理入力を作り、完了した結果を反映する。編集権も作業期間だけ管理する。
"""
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from DataManager.application_settings import ApplicationSettings
from DataManager.preparation.files import PreparationFiles
from DataManager.preparation.session import PreparationSession
from DataManager.storage import EditSession, Storage
from Domain.analysis import analyze_readings
from Domain.models import AnalysisPresets, ProcessingPresets, Settings
from Domain.processing import process_readings
from Domain.results import ReviewSummary
from UseCase.analysis import apply_analysis_result


def build_processing_presets(session: PreparationSession) -> ProcessingPresets:
    """ 保存用の構造から加工に必要な値だけを選び、Sessionと独立した入力を作る。
    """
    # 設定と入力行から、加工処理が使う値を集める。元の行モデルは処理へ渡さない。
    settings = session.settings
    return ProcessingPresets(
        threshold=settings.threshold,
        gain=settings.gain,
        generate_output=settings.generate_output,
        raw_values=[row.value for row in session.readings],
    )


def build_analysis_presets(session: PreparationSession) -> AnalysisPresets:
    """ 未加工の状態は拒否し、解析で使う測定行をSessionから切り離す。
    """
    if session.measurements is None:
        raise ValueError("解析の前に加工を実行してください")

    # 測定行もコピーし、解析用Presetsを編集している途中でSessionまで変わらないようにする。
    settings = session.settings
    return AnalysisPresets(
        threshold=settings.threshold,
        gain=settings.gain,
        generate_output=settings.generate_output,
        measurements=[row.model_copy(deep=True) for row in session.measurements],
    )


def apply_presets(
    session: PreparationSession,
    presets: AnalysisPresets,
):
    """ 完了した処理の保存対象を明示し、Sessionの該当項目へ反映する。
    """
    # 処理後の値を検証し、Sessionへ戻す設定と測定行を用意する。
    # この段階ではSessionを変更せず、Presetsとの参照共有も切り離す。
    checked = AnalysisPresets.model_validate(presets.model_dump(mode="python"))
    settings = Settings(
        threshold=checked.threshold,
        gain=checked.gain,
        generate_output=checked.generate_output,
    )

    # 反映する値が揃ったら、保存対象となるSessionの各項目を更新する。
    session.settings = settings
    session.measurements = checked.measurements


def process(session: PreparationSession):
    """ 入力を組み立て、加工が成功した場合だけSessionを更新する。
    """
    # Sessionから加工用のPresetsを作り、Domainの加工処理へ渡す。
    presets = build_processing_presets(session)
    result = process_readings(presets)

    # 加工に成功した結果をSessionへ反映する。ファイル保存は呼出側が別に実行する。
    apply_presets(session, result)


def analyze(session: PreparationSession) -> ReviewSummary:
    """ 解析用の独立したPresetsを並べ替え、完了後にSessionへ反映する。
    """
    # Sessionから解析入力を作り、評価結果と確認する並び順を計算する。
    presets = build_analysis_presets(session)
    result = analyze_readings(presets)

    # 結果をまず独立したPresetsへ適用し、検証を終えてからSessionへ戻す。
    apply_analysis_result(presets, result)
    apply_presets(session, presets)

    return result.summary


class PreparationEditor:
    """ 複数画面にまたがる編集権を保持する。Sessionはデータ、Filesは都度生成とする。

    画面の切替では閉じず、作業完了・取消時にopenのコンテキストを閉じる。
    """

    def __init__(self,
        session: PreparationSession,
        edit_session: EditSession,
    ):
        """ 今回の編集データと、その保存を許可する編集権を一組で保持する。
        """
        self._session = session
        self._edit = edit_session

    @classmethod
    @contextmanager
    def open(cls,
        settings: ApplicationSettings,
        directory: Path,
    ) -> Generator["PreparationEditor", None, None]:
        """ 既存の共有編集権を取得してから、一式を読み込む。
        """
        # 選択された作業フォルダを、起動設定で指定した保存場所の配下へ限定する。
        target = directory.resolve()
        if (
            not target.is_relative_to(settings.datasets_directory.resolve())
            or target == settings.datasets_directory.resolve()
        ):
            raise ValueError("前準備の対象はdatasets_directory配下のフォルダを指定してください")

        # 既存の共通管理場所を探し、ファイルを読み始める前にフォルダの編集権を取得する。
        storage = Storage.discover(target)
        with storage.edit(target) as edit_session:
            session = PreparationFiles(target).load(
                default_settings=settings.default_settings,
            )

            # 読込中に権利が失効していないか確認し、呼出側へ編集の窓口を渡す。
            # yieldから戻るとStorage.editを抜けるため、正常終了・例外の両方で編集権を片付ける。
            edit_session.check()
            yield cls(session, edit_session)

    @property
    def session(self) -> PreparationSession:
        """ AppContextへ引き継ぐ同じ編集データを返す。編集権は含めない。
        """
        return self._session

    def save(self,
        session: PreparationSession,
    ) -> tuple[str, ...]:
        """ 現在の作業対象と権利を確認し、都度生成するFilesで差分を保存する。
        """
        # 値が同じでも、別の編集で生成されたSessionは今回の保存対象にしない。
        if session is not self._session:
            raise ValueError("この編集で開いたSessionだけを保存できます")
        self._edit.check()

        # 保存時だけFilesを作り、最終置換の直前にも編集権を確認する処理を渡す。
        files = PreparationFiles(
            session.directory,
            commit_guard=self._edit.commit_guard,
        )
        return files.save(session)
