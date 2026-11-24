""" 空のフォルダからStorageの公開APIを順番に確認する。
"""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from portalocker.exceptions import AlreadyLocked

from DataManager.errors import ConfigurationError
from DataManager.storage import EditConflictError, EditRevokedError, Storage


class DemoInterrupted(RuntimeError):
    """ withの途中で処理を中断するために実行例が送出する例外。
    """


def open_storage(root: Path) -> Storage:
    """ 未設定の探索、初期設定、設定済みルートの再利用を確認する。
    """
    # 空の場所を探し、findはNone、discoverは例外を返すことを比較する。
    shared = root / "shared"
    directory = shared / "work-a"
    print("\n[1] 空のフォルダから保存領域を設定する")
    assert not list(root.iterdir())
    assert Storage.find(directory) is None
    print("    find(work-a) → None")
    try:
        Storage.discover(directory)
    except ConfigurationError:
        print("    discover(work-a) → ConfigurationError。保存先は作成されません")
    else:
        raise AssertionError("未設定の保存先を開けました")
    assert not list(root.iterdir())

    # 共有ルートを初期化し、全端末が参照する識別ファイルと管理フォルダを確認する。
    print("    shared を初期化し、管理フォルダは settings/application_control に置きます")
    storage = Storage.initialize(shared, control_directory="settings/application_control")
    descriptor = shared / "storage.json"
    control = storage.control_directory
    assert control == shared / "settings" / "application_control"
    assert (control / "guards").is_dir() and (control / "editors").is_dir()
    original = descriptor.read_text(encoding="utf-8")
    assert json.loads(original)["control_directory"] == "settings/application_control"
    print(f"    initialize(shared) → {descriptor.relative_to(root)}、guards/、editors/ を作成")
    print(f"    storage.json の内容 → {original}")

    # 同じルートを再初期化してもIDが変わらないことを、初回のstorage.jsonと比較する。
    reopened = Storage.initialize(shared)
    assert reopened.root == shared and descriptor.read_text(encoding="utf-8") == original
    assert Storage(shared).root == shared

    # 作業フォルダを起点にしても、探索や選択が親の保存領域を指すことを確かめる。
    found = Storage.find(directory)
    assert found is not None and found.root == shared
    assert found.control_directory == control
    assert Storage.discover(directory).root == shared
    assert Storage.select(directory).root == shared
    assert not directory.exists()
    print("    初期化の再実行でも storage.json は同じ。コンストラクターでも開けます")
    print("    find / discover / select(work-a) の root は同じ shared。work-a はまだ未作成です")

    # 親にも保存領域がない場所を選び、selectが新規設定する条件を確かめる。
    selected = Storage.select(root / "selected")
    assert selected.root == root / "selected"
    assert (selected.root / "storage.json").is_file()
    print("    select(selected) は、領域が見つからなければその場所を初期化します")
    return storage


def check_file_lock(storage: Storage, target: Path):
    """ 同じファイル用ガードの取得を競合させ、データ本体への直接操作も確認する。
    """
    # 同じ保存領域を別インスタンスで開き、後からアクセスする側を用意する。
    guards = storage.control_directory / "guards"
    # 同一プロセス内の別インスタンスで競合を再現する。端末間・SMBの動作確認は別途行う。
    other = Storage.discover(target.parent)
    print("\n[2] file_guard() は、同じパスに対応する管理用 .lock を取り合う")
    print(f"    対象 → {target.relative_to(storage.root)}")
    # 先行側でガードを保持し、実際のパスと対象ファイルが記録されたJSONを確認する。
    with storage.file_guard(target, timeout=0) as info:
        guard, = guards.glob("file-*.lock")
        assert info.resources == ("work-a/notes.txt",)
        print(f"    取得したガード → {guard.relative_to(storage.root)}")
        # 排他中に別ハンドルで読めない環境では、取得側が書き込んだ内容を使って表示する。
        try:
            content = guard.read_text(encoding="utf-8")
        except PermissionError:
            print("    排他中は別ハンドルで読めないため、取得時に書き込んだ情報を表示します")
            content = info.model_dump_json(indent=2)
        else:
            assert json.loads(content) == info.model_dump(mode="json")
        print(content.rstrip())

        # 用途をreadに変えても同じガードを取り合う。timeout=0で待たずに拒否されることを確かめる。
        print("    先行のガードを保持したまま、後続から同じ対象の読み取り用ガードを要求します")
        try:
            with other.file_guard(target, timeout=0, purpose="read"):
                raise AssertionError("先行保持中に同じガードを取得できました")
        except AlreadyLocked as error:
            detail = str(error)
            assert "操作=read" in detail and str(guard) in detail
            assert "直近の取得記録=操作 save" in detail
            assert f"PID {info.process_id}" in detail
            print(f"    後続の with 本体には入りません。{detail}")
        assert guard.is_file()

        # どのファイルが排他されているか確かめるため、ガードを保持したままデータ本体を直接操作する。
        print("    次は同じ .lock を保持したまま、データ本体を Path で操作します")
        renamed = target.rename(target.with_name("renamed.txt"))
        renamed.unlink()
        assert not target.exists() and not renamed.exists() and guard.is_file()
        target.write_text("直接操作で再作成\n", encoding="utf-8")
        assert target.read_text(encoding="utf-8") == "直接操作で再作成\n"
        print("    同じ .lock の保持中でも、Path でデータ本体を改名・削除・再作成できました")

    # 先行側の終了だけを変えて同じ取得を再試行し、拒否の条件が解消したことを確かめる。
    assert not guard.exists()
    with other.file_guard(target, timeout=0, purpose="read"):
        assert guard.is_file()
    assert not guard.exists()
    print("    先行の with を抜けると .lock が消え、同じガードを取得できます")


def check_edit(storage: Storage, target: Path, other_directory: Path, *, pause: bool = False):
    """ フォルダの編集権と、保存確定の短時間だけ存在するガードを観察する。
    """
    # 先行側と後続側が同じ管理場所で、同じフォルダの編集権を取り合う準備をする。
    directory = target.parent
    other = Storage.discover(directory)
    control = storage.control_directory
    print("\n[3] edit() は、同じフォルダの編集権を取り合う")
    # 編集権を取ってから待機し、その間に残る所有者JSONとガードの有無を調べる。
    assert storage.editor(directory) is None
    with storage.edit(directory) as session:
        owner_file, = (control / "editors").glob("*.json")
        # 実ファイルを手元で見たい場合だけ、編集権を維持したままEnterを待つ。
        if pause:
            print(owner_file)
            input("所有者JSONを確認したら Enter を押してください。")
        owner = other.editor(directory)
        assert owner == session.owner
        assert not list((control / "guards").glob("*.lock"))
        print(f"    所有者JSON → {owner_file.relative_to(storage.root)}")
        registration = json.loads(owner_file.read_text(encoding="utf-8"))
        assert registration["session_id"] == session.owner.session_id
        print(json.dumps(registration, ensure_ascii=False, indent=2))
        print("    編集中の待機状態では .lock は0件。editor() は登録された所有者を返します")

        # 先行側の所有者登録がある状態で、後続側が同じフォルダを編集開始できるか試す。
        print("    先行側が編集を続けている間に、後続側から同じフォルダを開きます")
        try:
            with other.edit(directory):
                raise AssertionError("所有者の登録中に同じフォルダの編集権を取得できました")
        except EditConflictError as error:
            assert str(directory) in str(error) and str(owner_file) in str(error)
            print(f"    同じフォルダへの edit() を拒否しました。{error}")
        assert other.editor(directory) == session.owner

        # 対象フォルダだけを変え、先行側が編集中でも取得できることを比較する。
        with other.edit(other_directory) as parallel:
            assert other.editor(other_directory) == parallel.owner
            print("    別フォルダの edit() は同時に取得できました")

        # checkで権利を確認した後、保存確定の間だけ保持するガードを観察する。
        print("    編集権を確認し、今度は保存確定時に現れる .lock を調べます")
        session.check()
        with session.commit_guard(target):
            guard, = (control / "guards").glob("editor-*.lock")
            print(f"    commit_guard() の中では {guard.relative_to(storage.root)} を保持して保存")
            target.write_text("編集権を確認して保存\n", encoding="utf-8")
        assert not guard.exists()
        assert owner_file.is_file()

    # 作業終了後は登録が消え、同じフォルダで後続側が編集を開始できることを確かめる。
    assert storage.editor(directory) is None and not owner_file.exists()
    assert target.read_text(encoding="utf-8") == "編集権を確認して保存\n"
    with other.edit(directory) as session:
        session.check()
    print("    作業終了で所有者JSONが消え、同じフォルダの edit() に成功しました")


def check_takeover(storage: Storage, target: Path):
    """ 明示的な引継ぎ後に、旧セッションからの保存を拒否することを確認する。
    """
    directory = target.parent
    print("\n[4] edit(force=True) で引き継いだ後は、旧セッションの保存を拒否する")
    # 旧セッションを開いたまま引き継ぐ。ExitStackで旧セッションを先に閉じられるようにする。
    original = target.read_text(encoding="utf-8")
    with ExitStack() as old_work:
        previous = old_work.enter_context(storage.edit(directory))
        # forceは所有者登録を切り替える指定。保持中のOSロックを無視する指定ではない。
        with Storage.discover(directory).edit(directory, force=True) as current:
            assert current.owner.session_id != previous.owner.session_id
            assert storage.editor(directory) == current.owner
            # 所有者のセッションIDを入れ替えた後、旧セッションが保存処理の本体へ入れるかを試す。
            print("    所有者を切り替えました。旧セッションから保存確定を試します")
            try:
                with previous.commit_guard(target):
                    raise AssertionError("失効した権利で保存箇所に到達しました")
            except EditRevokedError:
                print("    所有者のセッションIDが変わったため、旧 commit_guard() → EditRevokedError")
            assert target.read_text(encoding="utf-8") == original

            # 旧セッションの終了処理が、新セッションの所有者登録に影響するか確かめる。
            old_work.close()
            assert storage.editor(directory) == current.owner
            print("    旧セッションを閉じても、新しい所有者の登録は残ります")

            # 引継ぎ先の権利で同じデータを保存し、内容が更新されたことを確認する。
            with current.commit_guard(target):
                target.write_text("引継ぎ後の保存\n", encoding="utf-8")
            assert target.read_text(encoding="utf-8") == "引継ぎ後の保存\n"
            print("    新セッションでは保存に成功しました")
    assert storage.editor(directory) is None


def check_interruption(storage: Storage, target: Path):
    """ ロック取得後に処理を中断し、両方のwithが後始末することを確認する。
    """
    directory = target.parent
    guards = storage.control_directory / "guards"
    print("\n[5] 取得に成功した後で、作業中の例外を意図的に発生させる")

    # この例はPython例外による終了を扱う。プロセス強制終了ではwithの後始末は保証されない。
    # 後始末を試すため、両方の取得に成功したことを確認してから、内側のwithで中断する。
    try:
        with storage.edit(directory) as session:
            assert storage.editor(directory) == session.owner
            with storage.file_guard(target, timeout=0):
                assert len(list(guards.glob("file-*.lock"))) == 1
                print("    所有者JSONと .lock の両方を確認。ここで DemoInterrupted を発生させます")
                raise DemoInterrupted("処理中の中断を再現")
    except DemoInterrupted:
        # 両方のwithを抜けた後で、ガードファイルと所有者登録の両方が消えたか確認する。
        assert not list(guards.glob("file-*.lock"))
        assert storage.editor(directory) is None
        print("    例外で with を抜けると、.lock と所有者登録が解放されました")
    else:
        raise AssertionError("中断が実行されませんでした")

    # 後始末が済んだことを、同じ条件での再取得でも確かめる。
    with storage.edit(directory):
        with storage.file_guard(target, timeout=0):
            assert len(list(guards.glob("file-*.lock"))) == 1
    print("    中断後に同じ edit() と file_guard() を取り直せました")


def check_cleanup(storage: Storage, target: Path):
    """ 使用中と未使用のガードを並べ、清掃の判定条件を確認する。
    """
    print("\n[6] cleanup_guards() は、使用中のガードを残して既知の残存ガードを回収する")
    guards = storage.control_directory / "guards"
    # 清掃対象として、取得中・既知名で未取得・規約外の3種類を同じ場所にそろえる。
    with storage.edit(target.parent) as session:
        with storage.file_guard(target, timeout=0):
            active, = guards.glob("file-*.lock")
            leftover = guards / ("file-01.lock" if active.name == "file-00.lock" else "file-00.lock")
            unknown = guards / "unknown-demo.lock"
            leftover.write_text('{"demo": "OSロックを保持していない残存ガード"}\n', encoding="utf-8")
            unknown.touch()
            print(f"    {active.name} は保持中、{leftover.name} はファイルだけ残存、{unknown.name} は規約外")

            # ガードの保持中に清掃を実行し、削除できたものと保護されたものを照合する。
            print("    この3件がそろった状態で cleanup_guards() を実行します")
            report = storage.cleanup_guards()
            assert report.removed == (leftover,) and not leftover.exists()
            assert {item.path: item.kind for item in report.remaining} == {active: "busy", unknown: "unsafe"}
            assert active.is_file() and unknown.is_file()
            assert storage.editor(target.parent) == session.owner
            print(f"    削除 → {leftover.name}")
            for item in report.remaining:
                print(f"    残存 → {item.path.name} ({item.kind})")
            print("    フォルダの所有者JSONも残っています")
    # 使用中だったガードが消えるのは、清掃時ではなく、この作業を閉じた時点だと確認する。
    assert not active.exists()
    assert storage.editor(target.parent) is None
    print("    使用中だったガードは正常終了時に消えます。規約外の見本は残します")


def check_upgrade(root: Path):
    """ サンプル専用の旧管理情報を移行し、領域IDとデータを保持することを確認する。
    """
    print("\n[7] upgrade() は、サンプル用の旧規約を現在の規約へ移行する")
    # 移行前後を比較するため、旧規約の識別ファイル・旧ガード・データを別領域に用意する。
    legacy = root / "legacy"
    guards = legacy / "application_control" / "guards"
    guards.mkdir(parents=True)
    (guards.parent / "editors").mkdir()
    descriptor = legacy / "storage.json"
    descriptor.write_text('{"protocol": 1, "storage_id": "demo-legacy"}\n', encoding="utf-8")
    old_guard = guards / "old-demo.lock"
    old_guard.touch()
    data = legacy / "notes.txt"
    data.write_text("移行前からあるデータ\n", encoding="utf-8")

    # 旧規約のファイルがあっても discover では開けないことを先に確認する。
    try:
        Storage.discover(legacy)
    except ConfigurationError:
        print("    protocol=1 では discover() → ConfigurationError")
    else:
        raise AssertionError("旧規約を移行せずに開けました")

    # 明示的に移行し、領域IDとデータを引き継いだ状態で開き直せるか確かめる。
    upgraded = Storage.upgrade(legacy)
    assert upgraded.root == legacy
    assert Storage.discover(legacy).root == legacy
    assert json.loads(descriptor.read_text(encoding="utf-8")) == {"protocol": 2, "storage_id": "demo-legacy"}
    assert not old_guard.exists() and data.read_text(encoding="utf-8") == "移行前からあるデータ\n"
    print("    移行後は protocol=2 で開けます。領域IDとデータは同じで、旧ガードは消えました")


def run(root: Path, *, pause: bool = False):
    """ 新規フォルダの中だけで、Storageの動きを確認する。
    """
    # 実データと同じ管理場所を使わないよう、既存の保存領域外に実行例専用の場所を作る。
    root = root.resolve()
    if Storage.find(root.parent) is not None:
        raise ValueError("既存の保存領域の外にある新規フォルダを指定してください")
    root.mkdir(parents=True, exist_ok=False)
    print(f"サンプル専用の新規フォルダ → {root}")

    storage = open_storage(root)

    # ガードと所有者記録を追えるよう、比較用の2フォルダと小さなデータファイルを準備する。
    directory = storage.root / "work-a"
    other_directory = storage.root / "work-b"
    directory.mkdir()
    other_directory.mkdir()
    target = directory / "notes.txt"
    target.write_text("最初のサンプルデータ\n", encoding="utf-8")

    # まず短時間のファイル排他、次に作業中の編集権を確認し、両者の役割を分けて追う。
    check_file_lock(storage, target)
    check_edit(storage, target, other_directory, pause=pause)

    # 通常操作を確認した後に、権利の引継ぎ・例外・残存ガードの回収を順に試す。
    check_takeover(storage, target)
    check_interruption(storage, target)
    check_cleanup(storage, target)

    # 旧規約の移行は別の見本領域で行い、ここまで使った保存領域と混ぜない。
    check_upgrade(root)
    print("\n確認完了")


def main():
    """ 引数なしなら一時領域で実行し、指定された場合は確認結果を残す。
    """
    parser = argparse.ArgumentParser(description="空のフォルダからStorageの公開APIを確認")
    parser.add_argument("directory", nargs="?", type=Path, help="出力を残す場合の新規フォルダ")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--pause", action="store_true", help="編集中の所有者JSONを確認するために一時停止")
    mode.add_argument("--gui", action="store_true", help="PySide6の画面でガードの状態を操作して確認する")
    arguments = parser.parse_args()
    if arguments.gui:
        from View.storage_locks_gui import run as run_gui

        raise SystemExit(run_gui(arguments.directory))

    # 出力先の指定があれば見本ファイルを残す。既存のフォルダは実行対象にしない。
    if arguments.directory is not None:
        if arguments.directory.exists():
            parser.error("既存フォルダは上書きしません。新規フォルダを指定してください")
        run(arguments.directory, pause=arguments.pause)
        return

    # 出力先を省略した場合は一時領域で試し、途中で例外が出ても領域ごと片付ける。
    with TemporaryDirectory(prefix="dml-") as temporary:
        run(Path(temporary) / "demo", pause=arguments.pause)
    print("一時フォルダを削除しました。ファイルを残す場合は出力先を指定してください")


if __name__ == "__main__":
    main()
