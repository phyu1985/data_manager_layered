""" 編集窓口を除いても、Presetsの型推論が維持されることを確認する。
"""
from typing import assert_type
from pathlib import Path

from DataManager.application_settings import ApplicationSettings
from DataManager.preparation.session import PreparationSession
from DataManager.preparation.files import PreparationFiles
from Domain.accounts import UserModel
from Domain.models import ProcessingPresets
from pydantic import SecretStr

from UseCase.application_context import AppContext, LoginSession
from UseCase.login import LoginUseCase, list_users
from UseCase.preparation import PreparationEditor, build_processing_presets, build_analysis_presets

from Domain.analysis import analyze_readings
from Domain.models import AnalysisPresets
from UseCase.analysis import AnalysisWorkspace, apply_analysis_result
from UseCase.external_updates import ExternalUpdater
from Domain.results import AnalysisResult, ExternalUpdateResult, ReviewSummary


def verify_types(analysis: AnalysisWorkspace, updates: ExternalUpdater):
    assert_type(analysis.load(), AnalysisPresets)

    with analysis.edit() as presets:
        assert_type(presets, AnalysisPresets)
        assert_type(presets.threshold, float)
        presets.threshold = 110
        result = analyze_readings(presets)
        assert_type(result, AnalysisResult)
        assert_type(result.summary, ReviewSummary)
        apply_analysis_result(presets, result)
        analysis.save_settings(presets, overwrite=True)
        assert_type(updates.refresh(presets=presets), ExternalUpdateResult)



def verify_application_sessions(settings: ApplicationSettings, directory: Path):
    """ AppContextへ引き継いでも、SessionとPresetsの型が混ざらないことを確認する。
    """
    login = LoginUseCase(settings)
    assert_type(login.users, tuple[UserModel, ...])
    with login.open("yamada", SecretStr("example-only-password")) as session:
        assert_type(session, LoginSession)
    assert_type(list_users(settings), list[UserModel])
    files = PreparationFiles(directory)
    assert_type(files.load(default_settings=settings.default_settings), PreparationSession)

    context = AppContext(settings=settings)
    with PreparationEditor.open(settings, directory) as editor:
        context.preparation = editor.session
        session = context.preparation
        assert_type(session, PreparationSession)
        assert_type(build_processing_presets(session), ProcessingPresets)
        assert_type(build_analysis_presets(session), AnalysisPresets)
        assert_type(editor.save(session), tuple[str, ...])
    context.preparation = None
