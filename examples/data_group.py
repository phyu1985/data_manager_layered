""" グループ単位の編集権、加工・解析、info反映失敗からの再更新を人工データで確認する。
"""
import argparse
from pathlib import Path

from DataManager.storage import EditConflictError, Storage
from UseCase.data_group import DataGroupUseCase
from UseCase.sample_preparation import block_sample_info, prepare_group_sample as create_sample
from examples._output import example_output


def sample(directory: Path):
    """ 一つのグループを開いたまま、二対象の加工と解析を行う。
    """
    group_directory, settings = create_sample(directory)
    targets = [settings.datasets_directory / name for name in ("sample01", "sample02")]
    storage = Storage.discover(group_directory)

    # ここからグループ全体の編集期間。同じ権利を一覧の読込・加工・解析・管理情報の保存へ渡す。
    with DataGroupUseCase.open(group_directory, settings) as group:
        assert storage.editor_info(group_directory) is not None
        try:
            # 同じグループを別の操作として開き、配下の処理に入る前に拒否されることを確認する。
            with DataGroupUseCase.open(group_directory, settings):
                raise AssertionError("同じグループを二重に開けました")
        except EditConflictError:
            print("同じグループの二重編集を拒否しました")

        # 別グループは別の編集対象。同じStorageを使っても、こちらの作業まで禁止しない。
        other = directory / "group02"
        other.mkdir()
        other_settings = settings.model_copy(update={"datasets_directory": other / "data"})
        with DataGroupUseCase.open(other, other_settings):
            print("別グループは同時に開けます")

        # 一覧を読んで未加工の対象を選ぶ。process内では再読・加工・保存後にinfoと進捗を更新する。
        group.load(targets)
        group.select(lambda session: session.measurements is None)
        first = group.process(targets[0])
        assert first.status == "processed" and first.info_updated
        print("sample01の加工:", first.saved_files, "info反映:", first.info_updated)

        # infoの書込失敗だけを再現し、データ保存が済んだことを確認する。
        with block_sample_info(group_directory):
            # データ保存が成功してもinfo更新は失敗し得る。進捗で両者を区別することを確認する。
            second = group.process(targets[1])
            assert second.status == "processed" and not second.info_updated
            assert second.management_error
            assert (targets[1] / "measurements.jsonl").is_file()
            assert group.load_progress().datasets["sample02"].status == "info_pending"
            print("sample02はデータ保存成功・info反映失敗:", second.saved_files)

        # 更新ボタンを模擬する。保存済みデータを再読してinfoだけを反映し、再加工しない。
        saved_data = (targets[1] / "measurements.jsonl").read_bytes()
        group.refresh_info(targets[1])
        assert (targets[1] / "measurements.jsonl").read_bytes() == saved_data
        assert group.load_progress().datasets["sample02"].status == "processed"
        info = group.load_info()
        assert set(info.datasets) == {"sample01", "sample02"}
        assert info.operator_note == "管理者メモは自動反映で消さない"
        print("更新操作でinfoだけを再反映しました。データは書き直していません")

        # 加工済みの対象へ選択条件を切り替える。同じグループの権利を維持したまま解析する。
        group.select(lambda session: session.measurements is not None)
        for target in group.selected:
            result = group.analyze(target)
            assert result.status == "processed" and result.info_updated
            assert group.load_progress().datasets[target.name].operation == "analysis"
            print(target.name, "解析後の保存:", result.saved_files)

        # infoは編集途中の値ではなく、解析後に保存した測定順と一致することを確かめる。
        for session in group.sessions:
            assert session.measurements is not None
            assert group.load_info().datasets[session.directory.name].measurement_ids == tuple(
                row.measurement_id for row in session.measurements
            )
        assert storage.editor_info(group_directory) is not None

    # 外側のwithを抜けた時点でグループの権利を解放する。対象ごとの処理完了では解放しない。
    assert storage.editor_info(group_directory) is None
    assert not list((directory / "application_control" / "editors").glob("*.json"))
    print("グループ終了時に編集権を解放しました")
    print("管理情報:", group_directory / "management")


def main():
    parser = argparse.ArgumentParser(description="グループの編集権とinfo・進捗の反映")
    parser.add_argument("directory", type=Path, nargs="?", help="結果を残す新規出力先")
    arguments = parser.parse_args()
    with example_output(arguments.directory) as directory:
        if directory.exists():
            parser.error("未作成の出力先を指定してください")
        sample(directory.resolve())


if __name__ == "__main__":
    main()
