""" 本体の2ファイル構成を、旧配置から新しい保存先へ移す例。
"""
import argparse
from pathlib import Path
from DataManager.analysis_files import create_analysis_folder, open_analysis_folder
from DataManager.analysis_layout import AnalysisLayout
from DataManager.read_only_inputs import ReadOnlyInputError
from DataManager.repositories import ObjectRepository
from DataManager.storage import Storage
from Domain.models import AnalysisPresets, Measurement
from examples._output import example_output


def run(root: Path):
    root.mkdir(parents=True, exist_ok=False)

    # 旧配置のファイル名と保存版を宣言し、現在の配置とは別の保存先に入力例を作る。
    legacy = AnalysisLayout(name="legacy-example", settings="config.json", measurements="table.csv", settings_version=2)
    old = create_analysis_folder(root / "old", layout=legacy)
    presets = AnalysisPresets(threshold=3, gain=1, measurements=[Measurement(measurement_id="A", value=4)])
    old.save_initial(presets, {"operator_note": "keep"})
    original = {name: (root / "old" / name).read_bytes() for name in legacy.files}

    # 移行元は読取専用で開き、現在モデルへ復元した値を新しいフォルダへ保存する。
    source = open_analysis_folder(root / "old", layout=legacy)
    document = source.load()
    destination = create_analysis_folder(root / "new")
    destination.save_initial(document.presets, document.retained_values)
    assert destination.load().presets == document.presets
    assert destination.load().retained_values == {"operator_note": "keep"}
    assert all((root / "old" / name).read_bytes() == value for name, value in original.items())
    try:
        # 誤操作を模擬し、読取専用の決定版へ保存できないことを確認する。
        source.save_settings(document.presets, document.retained_values, overwrite=True)
    except PermissionError:
        pass
    else:
        raise AssertionError("決定版の保存先を更新してはいけません")
    try:
        # 既存の決定版を新規フォルダとして扱う操作も拒否し、元データの取り違えを防ぐ。
        create_analysis_folder(root / "old")
    except FileExistsError:
        pass
    else:
        raise AssertionError("既存フォルダを新規保存先として選んではいけません")
    # 同じFilesの保存制限に頼らず、別Repositoryによる上書きと未作成の配下への保存を試す。
    original_root = root / "old"
    repository = ObjectRepository(model=dict, base_directory=original_root)
    for target in (original_root / legacy.settings, original_root / "new-child" / "new.json"):
        try:
            repository.save(target, {"example": 1}, overwrite=True)
        except ReadOnlyInputError as error:
            print(error)
        else:
            raise AssertionError("参照元に別Repositoryから保存できてしまいました")

    # 別画面が誤ってStorageを初期化した場合も、参照元に管理情報ができないことを確認する。
    try:
        Storage.select(original_root)
    except ReadOnlyInputError:
        pass
    else:
        raise AssertionError("参照元にStorageを作成できてしまいました")
    assert {path.name for path in original_root.iterdir()} == set(original)
    assert all((original_root / name).read_bytes() == value for name, value in original.items())
    print("Layout migration:", root.resolve())


def main():
    parser = argparse.ArgumentParser(description="AnalysisFilesの保存構成切替")
    parser.add_argument("output", type=Path, nargs="?", help="結果を残す出力先")
    with example_output(parser.parse_args().output) as root:
        run(root)


if __name__ == "__main__":
    main()
