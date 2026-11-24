""" 別アプリ相当のサービス間で編集権を引き継ぎ、旧編集の保存を拒否する例。
"""
import argparse
from pathlib import Path

from DataManager import EditConflictError, EditRevokedError, Storage
from Domain.models import AnalysisPresets, Measurement
from UseCase.analysis import AnalysisWorkspace
from examples._output import example_output


def run(root: Path):
    """ ローカルでの動作例。実際のSMB・複数端末での確認を代替するものではない。
    """
    root.mkdir(parents=True, exist_ok=False)
    Storage.select(root)
    assert Storage.select(root / "datasets").root == root.resolve()
    directory = root / "datasets" / "sample01"

    # 同じフォルダを開く二つの窓口と、別フォルダ用の窓口で編集権の範囲を比較する。
    first = AnalysisWorkspace(directory)
    second = AnalysisWorkspace(directory)
    other = AnalysisWorkspace(root / "datasets" / "sample02")
    first.save_initial(
        AnalysisPresets(threshold=10, gain=1, measurements=[Measurement(measurement_id="a", value=20)]),
    )

    # 外側のwithで先行側の編集権を保ち、通常の二重編集が拒否される状態を作る。
    with first.edit() as old:
        old.threshold = 99
        # 別の解析フォルダは、最初の編集が続いていても処理できる。
        other.save_initial(old)
        try:
            with second.edit():
                raise AssertionError("通常編集の重複を許可してしまいました")
        except EditConflictError:
            pass

        # 明示的に所有者を切り替えて保存する。先行側のメモリ上の値が残っていても、保存権は失効する。
        with second.edit(force=True) as current:
            current.threshold = 15
            second.save_settings(current, overwrite=True)
            try:
                first.save_settings(old, overwrite=True)
                raise AssertionError("失効した編集を保存してしまいました")
            except EditRevokedError:
                print("強制引継ぎ後の旧セッションからの保存を拒否しました")

    # 両方の編集を閉じた後、新しい所有者の保存結果と管理ファイルの後始末を確認する。
    assert second.load().threshold == 15
    assert not list(root.rglob("*.lock"))
    assert not list(root.rglob(".data_manager_locks"))
    assert not list((root / "application_control" / "editors").iterdir())
    print(f"編集終了後の所有者情報は削除済み。一時ガードも削除済み。共通データ保存先: {root.resolve()}")


def main():
    parser = argparse.ArgumentParser(description="共有編集権の取得・強制引継ぎ")
    parser.add_argument("root", type=Path, nargs="?", help="結果を残す出力先")
    with example_output(parser.parse_args().root) as directory:
        run(directory)


if __name__ == "__main__":
    main()
