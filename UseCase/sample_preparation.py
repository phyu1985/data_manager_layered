""" CLIとGUIで共用する、逐次加工とグループ管理の架空データ。
"""
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from DataManager.application_settings import ApplicationSettings
from DataManager.management_files import GroupInfo
from DataManager.preparation.files import PreparationFiles
from DataManager.repositories import ObjectRepository, RowsRepository
from DataManager.settings_versions import SettingsDocument, create_settings_repository
from DataManager.storage import Storage
from Domain.models import Settings
from Domain.raw import RawReading


def prepare_batch_sample(directory: Path) -> ApplicationSettings:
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


def prepare_simple_batch_sample(directory: Path) -> ApplicationSettings:
    """ 基本のGUI用に、正常な入力と作成済み設定を二対象だけ用意する。
    """
    directory.mkdir(parents=True, exist_ok=False)
    Storage.select(directory)
    datasets = directory / "datasets"
    readings = RowsRepository(model=RawReading, base_directory=datasets)
    settings = create_settings_repository(datasets)

    # 例外や外部更新は再現せず、入力から加工結果へ変わる様子だけを比較する。
    for name, values in (("sample01", (100, 112, 130)), ("sample02", (200, 205, 220))):
        readings.save(Path(name) / "readings.csv", [RawReading(value=value) for value in values])
        settings.save(
            Path(name) / "settings.yaml",
            SettingsDocument(settings=Settings(threshold=10, gain=1), retained_values={}),
        )
    return ApplicationSettings(
        accounts_directory=directory / "accounts",
        datasets_directory=datasets,
        default_settings=Settings(threshold=10),
    )


def prepare_group_sample(directory: Path) -> tuple[Path, ApplicationSettings]:
    """ 一保存領域内にグループと、管理・データの兄弟ディレクトリを作る。
    """
    # 実データへ触れない新規領域を作り、全グループが参照するStorageを設定する。
    directory.mkdir(parents=True, exist_ok=False)
    Storage.select(directory)
    group = directory / "group01"
    data = group / "data"
    rows = RowsRepository(model=RawReading, base_directory=data)
    settings_repository = create_settings_repository(data)

    # 二対象の設定と生データを作る。加工結果はまだ保存せず、後のUseCaseで生成する。
    for name, gain in (("sample01", 1.0), ("sample02", 2.0)):
        rows.save(
            Path(name) / "readings.csv",
            [RawReading(value=value) for value in (100, 130, 112)],
        )
        settings_repository.save(
            Path(name) / "settings.yaml",
            SettingsDocument(settings=Settings(threshold=15, gain=gain), retained_values={}),
        )

    # 自動集約する値とは別に管理者メモを用意し、更新後も消えないことを確認する。
    ObjectRepository(model=GroupInfo, base_directory=group / "management").save(
        "info.json",
        GroupInfo(operator_note="管理者メモは自動反映で消さない"),
    )
    return group, ApplicationSettings(
        accounts_directory=directory / "accounts",
        datasets_directory=data,
        default_settings=Settings(threshold=15),
    )


def disable_sample_output(settings: ApplicationSettings, target: Path):
    """ 一覧を読み終えた後に別の編集操作で出力条件が変わる場面を再現する。
    """
    files = PreparationFiles(settings.datasets_directory)
    with Storage.discover(target).edit(target) as handle:
        changed = files.load(target, default_settings=settings.default_settings)
        changed.settings.generate_output = False
        files.save(changed, commit_guard=handle.commit_guard)


@contextmanager
def block_sample_info(group_directory: Path) -> Generator[None, None, None]:
    """ 架空データのinfoだけを一時的に書けなくし、反映待ちを再現する。
    """
    # 原本を退避し、書込先を一時的にディレクトリにする。処理後に元のinfoを戻す。
    path = group_directory / "management" / "info.json"
    backup = path.with_name("info.saved.json")
    path.rename(backup)
    try:
        path.mkdir()
        try:
            yield
        finally:
            path.rmdir()
    finally:
        backup.rename(path)
