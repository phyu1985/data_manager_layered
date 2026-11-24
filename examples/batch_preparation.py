""" 四つの人工データを一覧で読み、選択・加工・保存・スキップ・失敗を確認する。
"""
import argparse
from pathlib import Path

from DataManager.application_settings import ApplicationSettings
from DataManager.preparation.files import PreparationFiles
from DataManager.repositories import RowsRepository
from DataManager.settings_versions import SettingsDocument, create_settings_repository
from DataManager.storage import Storage
from Domain.models import Settings
from Domain.raw import RawReading
from UseCase.batch_preparation import BatchPreparationUseCase


def create_sample(directory: Path) -> ApplicationSettings:
    """ 作成済みの設定と未加工の入力を用意する。実データは使わない。
    """
    # 新規のサンプル領域に、加工可・不正な倍率・後で条件変更・初めから対象外の四対象を作る。
    directory.mkdir(parents=True, exist_ok=False)
    Storage.select(directory)
    datasets = directory / "datasets"
    readings = RowsRepository(model=RawReading, base_directory=datasets)
    settings = create_settings_repository(datasets)
    for name, gain, enabled in (
        ("ready", 1.0, True),
        ("invalid", 0.0, True),
        ("changed", 1.0, True),
        ("excluded", 1.0, False),
    ):
        readings.save(
            Path(name) / "readings.csv",
            [RawReading(value=value) for value in (100, 112, 130)],
        )
        settings.save(
            Path(name) / "settings.yaml",
            SettingsDocument(settings=Settings(threshold=10, gain=gain, generate_output=enabled), retained_values={}),
        )
    return ApplicationSettings(
        accounts_directory=directory / "accounts",
        datasets_directory=datasets,
        default_settings=Settings(threshold=10),
    )


def sample(directory: Path):
    """ 一つのUseCaseを画面の一覧操作に使い、対象の処理結果を順に受け取る。
    """
    settings = create_sample(directory)
    directories = [settings.datasets_directory / name for name in ("ready", "invalid", "changed", "excluded")]

    # 一覧画面の寿命で一つのUseCaseを保持する。内部のFilesも対象の切替えでは作り直さない。
    batch = BatchPreparationUseCase(settings)

    batch.load(directories)
    print("読込済み:", [session.directory.name for session in batch.sessions])
    batch.select(lambda session: session.measurements is None and session.settings.generate_output)
    print("選択済み:", [target.name for target in batch.selected])

    # 一覧表示後に別操作が設定を変更した状況を作る。処理前の再読で選択条件の変化を検出する。
    files = PreparationFiles(settings.datasets_directory)
    with Storage.discover(directories[2]).edit(directories[2]) as editing:
        changed = files.load(directories[2], default_settings=settings.default_settings)
        changed.settings.generate_output = False
        files.save(changed, commit_guard=editing.commit_guard)

    # 一対象ずつ処理して結果を受け取る。失敗・スキップがあっても、次の対象へ進める。
    for target in batch.selected:
        result = batch.process(target)
        print(target.name, result.status, result.saved_files, result.reason or "")

    # 保存した対象だけに結果ファイルができ、失敗・対象外のデータには作らないことを確認する。
    assert [result.status for result in batch.results] == ["processed", "failed", "skipped"]
    assert batch.results[0].saved_files == ("measurements.jsonl",)
    assert len(batch.sessions) == 4
    for name in ("invalid", "changed", "excluded"):
        assert not (settings.datasets_directory / name / "measurements.jsonl").exists()

    batch.load(directories)

    # 再読後のSessionで保存内容を確認する。一覧の再読では前の選択・進捗を引き継がない。
    ready = next(session for session in batch.sessions if session.directory.name == "ready")
    assert ready.measurements is not None
    assert [row.value for row in ready.measurements] == [0, 12, 30]
    assert batch.selected == ()
    print("再読後:", [(session.directory.name, session.measurements is not None) for session in batch.sessions])
    assert not list((directory / "application_control" / "editors").glob("*.json"))


def main():
    parser = argparse.ArgumentParser(description="一覧のSessionを保持し、対象を選んで逐次加工")
    parser.add_argument("directory", type=Path, help="未作成の出力先")
    arguments = parser.parse_args()
    if arguments.directory.exists():
        parser.error("未作成の出力先を指定してください")
    sample(arguments.directory.resolve())


if __name__ == "__main__":
    main()
