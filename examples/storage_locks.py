""" 保存先の選択・単独入出力・共有編集と、一時ロックの後始末を確認する例。
"""
import argparse
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from portalocker.exceptions import LockException

from DataManager import EditConflictError, LockCleanupReport, ObjectRepository, RowsRepository, Storage
from Domain.models import AnalysisPresets, Measurement
from UseCase.analysis import AnalysisWorkspace
from UseCase.storage import storage_session


def read_input(root: Path) -> Measurement:
    """ サンプル入力を読み、入力フォルダに補助ファイルが増えないことを確認する。
    """
    directory = root / "input"
    directory.mkdir()
    source = directory / "reading.json"
    source.write_text('{"measurement_id": "a", "value": 20}\n', encoding="utf-8")
    repository = ObjectRepository(model=Measurement, base_directory=directory)

    reading = repository.load(source)
    assert list(directory.iterdir()) == [source]
    print(f"[1] 入力の読込み: {reading.measurement_id}={reading.value:g}。補助ファイルは増えません")
    return reading


def save_standalone(root: Path, reading: Measurement) -> list[Measurement]:
    """ 保存領域外で保存・追記・再読し、ロックが残らないことを確認する。
    """
    directory = root / "standalone"
    repository = RowsRepository(model=Measurement, base_directory=directory)
    repository.save("readings.jsonl", [reading])
    repository.append_jsonl("readings.jsonl", [Measurement(measurement_id="b", value=30)])

    readings = repository.load("readings.jsonl")
    assert len(readings) == 2
    assert {path.name for path in directory.iterdir()} == {"readings.jsonl"}
    print("[2] 単独ファイルの保存・追記・再読: 2件。処理後の.lockは0件です")
    return readings


def check_file_lock(storage: Storage):
    """ 保存用のガードがある間は同じファイルへの上書きが失敗し、解放後は成功する。
    """
    target = storage.root / "file-demo" / "reading.json"
    guards = storage.root / "application_control" / "guards"
    repository = ObjectRepository(
        model=Measurement,
        base_directory=target.parent,
        lock_timeout_seconds=0,
    )
    original = Measurement(measurement_id="a", value=20)
    replacement = Measurement(measurement_id="a", value=30)
    repository.save(target, original)
    original_bytes = target.read_bytes()

    print(f"[4] 保存用ロックを保持: {target.relative_to(storage.root).as_posix()}")
    with storage.file_guard(target, timeout=0) as info:
        guard, = guards.glob("file-*.lock")
        assert info.process_id == os.getpid()
        assert info.resources == ("file-demo/reading.json",)
        assert info.purpose == "save"
        assert info.acquired_at.utcoffset() is not None
        print(f"    .lock: {guard.relative_to(storage.root).as_posix()}")
        try:
            contents = guard.read_text(encoding="utf-8")
        except PermissionError:
            print("    排他中のため、取得側が.lockへ書き込んだJSONを表示します")
            contents = info.model_dump_json(indent=2)
        else:
            assert json.loads(contents) == info.model_dump(mode="json")
        print(contents.rstrip())

        try:
            repository.save(target, replacement, overwrite=True)
        except LockException as error:
            print(f"    同じファイルへの上書きを拒否: {type(error).__name__}")
        else:
            raise AssertionError("ロック中の上書きを許可してしまいました")

        assert guard.exists()
        assert target.read_bytes() == original_bytes
        print("    拒否後も.lockは存在し、元のファイル内容は同じです")

    assert not list(guards.iterdir())
    repository.save(target, replacement, overwrite=True)
    assert repository.load(target) == replacement
    assert not list(guards.iterdir())
    print("    解放後: 同じ上書きに成功し、値は30になりました。.lockは0件です")


def edit_shared(root: Path, readings: list[Measurement]):
    """ 共通ルートに管理場所を集約し、ガードの寿命と編集競合を確認する。
    """
    shared = root / "shared"
    storage = Storage.select(shared)
    directory = shared / "datasets" / "sample01"
    assert Storage.select(directory).root == shared
    assert not directory.exists()
    print(f"[3] データ保存先を一度設定: {shared}")
    print("    配下のsample01も同じ管理場所を使います")

    check_file_lock(storage)

    guards = shared / "application_control" / "guards"
    editors = shared / "application_control" / "editors"
    first = AnalysisWorkspace(directory)
    second = AnalysisWorkspace(directory)
    other = AnalysisWorkspace(shared / "datasets" / "sample02")
    first.save_initial(AnalysisPresets(threshold=10, gain=1, measurements=readings))

    with first.edit() as presets:
        owner = storage.editor(directory)
        assert owner is not None
        owner_file, = editors.glob("*.json")
        contents = owner_file.read_text(encoding="utf-8")
        assert json.loads(contents)["session_id"] == owner.session_id
        assert not list(guards.iterdir())
        print("[5] sample01の編集中: .lockは0件で、所有者JSONが1件あります")
        print(f"    所有者JSON: {owner_file.relative_to(shared).as_posix()}")
        print(json.dumps(json.loads(contents), indent=2, ensure_ascii=False))

        try:
            with second.edit():
                raise AssertionError("同じ解析への二重編集を許可してしまいました")
        except EditConflictError as error:
            print(f"    別Workspaceから同じ解析を開くと拒否: {error}")

        assert owner_file.read_text(encoding="utf-8") == contents

        other.save_initial(presets)
        print("    別の解析sample02は、sample01の編集中でも保存できます")
        presets.threshold = 15
        first.save_settings(presets, overwrite=True)

    assert storage.editor(directory) is None
    assert not list(editors.iterdir())
    assert not list(guards.iterdir())
    with second.edit() as presets:
        assert presets.threshold == 15
    print("    編集終了後: 所有者JSONが消え、別Workspaceで開けました。保存済みのしきい値は15です")

    try:
        with storage.file_guard(directory / "settings.yaml", timeout=0):
            raise InterruptedError("この例で意図的に発生させる中断")
    except InterruptedError:
        pass
    assert not list(guards.iterdir())
    print("[6] 処理中に例外が発生した場合も、一時ガードを削除しました")


def show_cleanup(phase: str, report: LockCleanupReport):
    """ 開始時・終了時の削除件数と、保護した対象を表示する。
    """
    label = "開始時" if phase == "startup" else "終了時"
    print(f"    {label}の清掃: 削除{len(report.removed)}件、残存{len(report.remaining)}件")


def check_cleanup(root: Path):
    """ 残存ガードを再現し、開始・終了時の清掃と使用中の保護を確認する。
    """
    storage = Storage.discover(root / "shared")
    guard = storage.root / "application_control" / "guards" / "file-00.lock"
    guard.write_text('{"sample": "開始時に残っていたガード"}\n', encoding="utf-8")
    print("[7] サンプルの残存ガードを作り、保存領域の利用開始時に清掃します")
    with storage_session(storage, on_cleanup=show_cleanup):
        assert not guard.exists()
        directory = storage.root / "datasets" / "sample01"
        with storage.edit(directory):
            with storage.file_guard(directory / "settings.yaml", timeout=0):
                report = storage.cleanup_guards()
                assert len(report.remaining) == 1 and report.remaining[0].kind == "busy"
                assert report.remaining[0].path.exists()
                assert storage.editor(directory) is not None
                print("[8] 使用中のガードと編集者情報を保護しました")
                print(f"    使用中: {report.remaining[0].path} / {report.remaining[0].reason}")
        guard.write_text('{"sample": "終了時に残っていたガード"}\n', encoding="utf-8")
        print("[9] 利用終了時にも残存ガードの清掃を行います")
    assert not guard.exists()


def run(root: Path):
    """ 新規フォルダにサンプルだけを作り、各段階と最後のファイル一覧を表示する。
    """
    root = root.resolve()
    if Storage.find(root.parent) is not None:
        raise ValueError("単独利用も確認するため、既存の保存領域の外にある新規フォルダを指定してください")
    root.mkdir(parents=True, exist_ok=False)

    print(f"サンプルの作成先: {root}\n")
    reading = read_input(root)
    readings = save_standalone(root, reading)
    edit_shared(root, readings)
    check_cleanup(root)

    assert not list(root.rglob("*.lock"))
    assert not list(root.rglob(".data_manager_locks"))
    assert list(root.rglob("application_control")) == [root / "shared" / "application_control"]
    print("\n確認完了: 残った.lockは0件、管理場所はshared直下の一か所です")
    print("処理後の配置:")
    for path in sorted(root.rglob("*")):
        suffix = "/" if path.is_dir() else ""
        print(f"  {path.relative_to(root).as_posix()}{suffix}")


def main():
    """ 引数なしなら一時領域で実行し、保存先を指定した場合だけ結果を残す。
    """
    parser = argparse.ArgumentParser(description="保存先の設定と.lockの後始末を一度に確認")
    parser.add_argument("directory", nargs="?", type=Path, help="結果を残す場合の新規フォルダ")
    arguments = parser.parse_args()

    if arguments.directory is not None:
        if arguments.directory.exists():
            parser.error("既存フォルダは上書きしません。新規フォルダを指定してください")
        run(arguments.directory)
        print("\n生成したサンプルを残しました。上記の配置を確認できます")
        return

    with TemporaryDirectory(prefix="data-manager-locks-") as temporary:
        run(Path(temporary) / "demo")
    print("\n一時ディレクトリを削除しました。結果を残す場合は保存先を引数で指定してください")


if __name__ == "__main__":
    main()
