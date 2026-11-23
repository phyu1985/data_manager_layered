""" グループ単位の編集権、加工・解析、info反映失敗からの再更新を人工データで確認する。
"""
import argparse
from pathlib import Path

from DataManager.application_settings import ApplicationSettings
from DataManager.management_files import GroupInfo
from DataManager.repositories import ObjectRepository, RowsRepository
from DataManager.settings_versions import SettingsDocument, create_settings_repository
from DataManager.storage import EditConflictError, Storage
from Domain.models import Settings
from Domain.raw import RawReading
from UseCase.data_group import DataGroupUseCase


def create_sample(directory: Path) -> tuple[Path, ApplicationSettings]:
    """ 一保存領域内にグループと、管理・データの兄弟ディレクトリを作る。
    """
    directory.mkdir(parents=True, exist_ok=False)
    Storage.select(directory)
    group = directory / "group01"
    data = group / "data"
    rows = RowsRepository(model=RawReading, base_directory=data)
    settings_repository = create_settings_repository(data)
    for name, gain in (("sample01", 1.0), ("sample02", 2.0)):
        rows.save(
            Path(name) / "readings.csv",
            [RawReading(value=value) for value in (100, 130, 112)],
        )
        settings_repository.save(
            Path(name) / "settings.yaml",
            SettingsDocument(settings=Settings(threshold=15, gain=gain), retained_values={}),
        )
    ObjectRepository(model=GroupInfo, base_directory=group / "management").save(
        "info.json",
        GroupInfo(operator_note="管理者メモは自動反映で消さない"),
    )
    return group, ApplicationSettings(
        accounts_directory=directory / "accounts",
        datasets_directory=data,
        default_settings=Settings(threshold=15),
    )


def sample(directory: Path):
    """ 一つのグループを開いたまま、二対象の加工と解析を行う。
    """
    group_directory, settings = create_sample(directory)
    targets = [settings.datasets_directory / name for name in ("sample01", "sample02")]
    storage = Storage.discover(group_directory)

    with DataGroupUseCase.open(group_directory, settings) as group:
        assert storage.editor(group_directory) is not None
        try:
            with DataGroupUseCase.open(group_directory, settings):
                raise AssertionError("同じグループを二重に開けました")
        except EditConflictError:
            print("同じグループの二重編集を拒否しました")

        other = directory / "group02"
        other.mkdir()
        other_settings = settings.model_copy(update={"datasets_directory": other / "data"})
        with DataGroupUseCase.open(other, other_settings):
            print("別グループは同時に開けます")

        group.load(targets)
        group.select(lambda session: session.measurements is None)
        first = group.process(targets[0])
        assert first.status == "processed" and first.info_updated
        print("sample01の加工:", first.saved_files, "info反映:", first.info_updated)

        info_path = group_directory / "management" / "info.json"
        backup = info_path.with_name("info.saved.json")
        info_path.rename(backup)
        info_path.mkdir()
        try:
            second = group.process(targets[1])
            assert second.status == "processed" and not second.info_updated
            assert second.management_error
            assert (targets[1] / "measurements.jsonl").is_file()
            assert group.load_progress().datasets["sample02"].status == "info_pending"
            print("sample02はデータ保存成功・info反映失敗:", second.saved_files)
        finally:
            info_path.rmdir()
            backup.rename(info_path)

        saved_data = (targets[1] / "measurements.jsonl").read_bytes()
        group.refresh_info(targets[1])
        assert (targets[1] / "measurements.jsonl").read_bytes() == saved_data
        assert group.load_progress().datasets["sample02"].status == "processed"
        info = group.load_info()
        assert set(info.datasets) == {"sample01", "sample02"}
        assert info.operator_note == "管理者メモは自動反映で消さない"
        print("更新操作でinfoだけを再反映しました。データは書き直していません")

        group.select(lambda session: session.measurements is not None)
        for target in group.selected:
            result = group.analyze(target)
            assert result.status == "processed" and result.info_updated
            assert group.load_progress().datasets[target.name].operation == "analysis"
            print(target.name, "解析後の保存:", result.saved_files)

        for session in group.sessions:
            assert session.measurements is not None
            assert group.load_info().datasets[session.directory.name].measurement_ids == tuple(
                row.measurement_id for row in session.measurements
            )
        assert storage.editor(group_directory) is not None

    assert storage.editor(group_directory) is None
    assert not list((directory / "application_control" / "editors").glob("*.json"))
    print("グループ終了時に編集権を解放しました")
    print("管理情報:", group_directory / "management")


def main():
    parser = argparse.ArgumentParser(description="グループの編集権とinfo・進捗の反映")
    parser.add_argument("directory", type=Path, help="未作成の出力先")
    arguments = parser.parse_args()
    if arguments.directory.exists():
        parser.error("未作成の出力先を指定してください")
    sample(arguments.directory.resolve())


if __name__ == "__main__":
    main()
