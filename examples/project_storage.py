""" 工事のダミー構成をコピーし、ログイン・データ単位の編集・確定後の参照を追う。

空の.datは波形として読まない。加工結果と進捗は架空の記録で、元のダミー構成には書き込まない。
"""
import argparse
from contextlib import ExitStack
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from typing import Any

from DataManager.file_io import lock_data_file
from DataManager.model_conversion import ModelBinding
from DataManager.serializers.yaml import YamlSerializer
from DataManager.text_encoding import decode_text
from DataManager.login_locks import LoginConflictError, hold_login_lock
from DataManager.read_only_inputs import ReadOnlyInputError, register_path_read_only
from DataManager.repositories import ObjectRepository, RowsRepository
from DataManager.storage import EditConflictError, EditHandle, EditRevokedError, Storage


SAMPLES = Path(__file__).parent / "debug_test_data"


def snapshot(directory: Path) -> dict[str, bytes]:
    """ 参照専用の入力側に、ファイルの追加・削除・内容変更がないことを確認するために控える。
    """
    return {str(path.relative_to(directory)): path.read_bytes() for path in directory.rglob("*") if path.is_file()}


def save_sample_results(project: Path, raw_directory: Path, handle: EditHandle):
    """ 一つのデータの.datごとに結果を作り、propertyと工事全体の進捗へ反映する。
    """
    # Repositoryへ、今回の担当者が取得したhandleの保存確認関数を渡す。
    # ここではまだ関数を呼ばない。save時に一時ファイルを完成させ、本体を置き換える直前に
    # 共有管理場所の所有者IDとhandleのIDを照合するための接続である。
    results = ObjectRepository(model=dict, base_directory=project, commit_guard=handle.commit_guard)
    progress = RowsRepository[dict[str, Any]](model=dict, base_directory=project, commit_guard=handle.commit_guard)

    for raw in sorted(raw_directory.glob("*.dat")):
        # 編集権の単位はデータ1。001/002ごとの担当者は作らず、この一人が順に処理する。
        # 加工に入る前の確認。戻った後に別端末へ引き継がれる可能性はあるため、
        # このcheckだけを根拠に保存せず、上で接続したcommit_guardでも再確認する。
        handle.check()

        record = {"dataset": handle.directory.name, "raw_file": raw.name, "status": "sample_processed"}
        results.save(handle.directory / raw.stem / "result.json", record)

        # 工事共通のsummaryは、データ1・データ2の担当者が同じファイルを更新する。
        # append内部のファイルガードで読込から置換まで保護し、先行側の進捗を残して追加する。
        # Repositoryを通さず「load→ロック解放→save」と分けると、他者の更新を消すおそれがある。
        progress.append("config/summary.jsonl", [record])

    # データ固有の進捗は自分のpropertyへ保存する。工事全体のsummaryはappendの内部で
    # 同じファイルガードを取り、再読込→追加→置換するため、別データからの更新も取りこぼさない。
    rows = [{"raw_file": raw.name, "status": "sample_processed"} for raw in sorted(raw_directory.glob("*.dat"))]
    progress.save(handle.directory / "property/progress.jsonl", rows)
    print(f"    {handle.directory.name}: {len(rows)}件を記録（.datの解析自体は模擬）")


def show_editing(root: Path) -> tuple[Path, Path]:
    """ 編集する工事にだけStorageを設定し、二人が別データの権利を同時に持つ。
    """
    project = root / "A工事データフォルダ"
    raw = root / "生データ保管先/A工事/データグループ1"
    shared = root / "application/shared"

    shared.mkdir(parents=True)
    original_raw = snapshot(root / "生データ保管先")

    # 生データのパスをプロセス内メモリへ登録する。以降の保存はguard_path_changeが
    # この登録と照合して拒否し、Repositoryの読込は入力側へ管理ファイルを作らない経路を使う。
    register_path_read_only(root / "生データ保管先")

    # 初期化は工事の共有設定を一度作る処理。project/storage.jsonに領域IDと管理場所を記録する。
    # Storageルートは工事全体だが、ここで工事全体の編集権を取得するわけではない。
    storage = Storage.initialize(project, control_directory="config/application_control")

    # 別端末の窓口を模擬する。同じstorage.jsonを開くため、独立した管理場所にはならない。
    peer = Storage(project)

    metadata = ObjectRepository(model=dict, base_directory=project)
    metadata.save("config/info.yaml", {"finalized": False}, overwrite=True)
    RowsRepository(model=dict, base_directory=project).save("config/summary.jsonl", [])

    data1 = project / "データグループ1/データ1"
    data2 = project / "データグループ1/データ2"
    print("[1] ログインは工事に依存しない共通application/sharedで保持")

    # 同一プロセスで二人分の取得順序を模擬する。実運用では別端末が同じsharedを参照する。
    # ExitStackは画面遷移をまたいで保持し、ログアウト時にcloseする使い方にも対応する。
    with ExitStack() as work:
        # alice/bobはアプリの利用者ID。同じshared/login_locksへID別の.lockを作り、
        # OSロックはこのExitStackを閉じるまで保持する。工事を変えても同じIDは競合する。
        # StorageのEditorInfo.userはOS利用者名であり、このログインIDが自動で入るわけではない。
        work.enter_context(hold_login_lock(shared, "alice"))
        work.enter_context(hold_login_lock(shared, "bob"))

        try:
            # aliceの最初のログインを保持したまま、同じIDで二度目の取得を試す。
            # 取得段階で失敗するのが期待結果で、with本体まで進んだら排他が機能していない。
            with hold_login_lock(shared, "alice"):
                raise AssertionError("同じユーザーの二重ログインが通りました")
        except LoginConflictError:
            print("    aliceの二重ログインは拒否。bobのログインは並行可能")

        # firstは担当者Aのデータ1、secondは担当者Bのデータ2の編集権である。
        # config/application_control/editorsへ対象別の所有者JSONが作られ、作業中は記録が残る。
        # この二つが同時に取得できることで、データグループ内の手分けが可能と分かる。
        first = work.enter_context(storage.edit(data1))
        second = work.enter_context(peer.edit(data2))
        print("[2] データ1とデータ2の編集権を同時に保持")

        try:
            # 別のStorageインスタンスからでも、データ1の共有所有者記録は同じである。
            # firstが有効な間は拒否される。データ2の編集権が取れたこととは別の確認である。
            with peer.edit(data1):
                raise AssertionError("同じデータの編集権を取得できました")
        except EditConflictError:
            print("    データ1の別担当者による編集は拒否")

        save_sample_results(project, raw / "データ1", first)
        save_sample_results(project, raw / "データ2", second)

        summary = RowsRepository(model=dict, base_directory=project).load("config/summary.jsonl")

        # データ1の2件とデータ2の3件が共通summaryに残り、後からの保存で消えていない。
        assert len(summary) == 5

        # forceはロックファイルの削除ではない。共有の所有者IDを切り替え、旧ハンドルを失効させる。
        print("[3] 明示的な強制引継ぎでは、以前の編集者の保存を拒否")
        target = data1 / "001/result.json"
        before = target.read_bytes()

        # 現在の所有者をAのfirstからBの新しいセッションIDへ切り替える。
        # Aのwithや画面は開いたままだが、そのfirstは失効する。実行中の保存ガードがあれば
        # 終了を待ってから切り替え、AのプロセスやOSロックを強制終了する操作ではない。
        with peer.edit(data1, force=True) as takeover:
            # あえて引継ぎ先のtakeoverではなく、古いfirstの確認関数を接続する。
            # 「権利を失ったAが、手元に残る未保存データをsaveした」状況を再現するためである。
            revoked = ObjectRepository(model=dict, base_directory=project, commit_guard=first.commit_guard)

            try:
                # overwriteは既存ファイルの置換許可だけで、編集権の失効を無視する指定ではない。
                # 保存確定時にfirstのIDと共有側の現在のID（B）を照合し、不一致で例外になる。
                revoked.save(target, {"status": "must_not_save"}, overwrite=True)
            except EditRevokedError:
                # 保存を拒否されたことが、この確認では期待どおりの結果である。
                print("    古い編集権での保存を拒否。引継ぎ先の登録と保存済みの結果を保持")
            else:
                # 例外なくsaveが戻れば、不正な上書きを許したことになるので例を失敗させる。
                raise AssertionError("失効した編集権で保存できました")

            # observe_folderの戻り値は（確定元、所有者情報）。失敗したAの保存処理が
            # Bの所有者記録を誤って削除していないことと、本体が元のbytesのままであることを確認する。
            assert storage.observe_folder(data1)[1] == takeover.owner
            assert target.read_bytes() == before

    # ExitStackを抜けると、現在の自分に属する記録だけが片付く。
    # ここでは全作業の終了後に、所有者記録もログインのOSロックも残っていないことを確認する。
    assert storage.observe_folder(data1)[1] is None and storage.observe_folder(data2)[1] is None
    assert not tuple((shared / "login_locks").glob("*.lock"))
    assert snapshot(root / "生データ保管先") == original_raw
    print("[4] 編集とログインの終了で所有者記録・一時.lockを解放")
    print(f"    管理場所: {storage.control_directory}")
    print("    finalization.guardは確定操作と保存を同期する固定ファイルとして残る（手動削除しない）")

    # 確定処理はまだ書込み可能なうちに行う。以後、既存の編集ハンドルも保存できない。
    metadata.save("config/info.yaml", {"finalized": True}, overwrite=True)

    # info.yamlはアプリ向けの確定情報。Storageの保存拒否は別に、application_controlの
    # finalized.jsonへ対象を記録して働く。既存handleも保存時に再確認するため拒否される。
    storage.finalize(project)

    return project, shared


def show_archive(root: Path, project: Path, shared: Path):
    """ 管理ファイルを持たない既存の確定データを、対象側への書込みなしで読む。
    """
    archive = root / "確定済みA工事"

    # 実運用では既に存在する確定済み工事を選ぶ。ここだけはサンプルを作るためコピーする。
    shutil.copytree(project, archive, ignore=shutil.ignore_patterns("storage.json", "application_control"))
    before = snapshot(archive)

    # モード判定前はまだメモリ登録していない。入口の確定情報だけはデータ本体をrbで読み、
    # 残存storage.jsonがあっても管理ガードを作らない。この後の通常読込はRepositoryへ戻す。
    # .lockを別に作るのではなく、既存info.yamlのファイル本体へOSの共有ロックを取る。
    # ここで読むのは確定判定の材料だけで、まだ通常データの参照専用経路には入っていない。
    with lock_data_file(archive / "config/info.yaml", timeout_seconds=10, mode="rb") as stream:
        info_text, _ = decode_text(stream.read())

    info = YamlSerializer().loads(info_text, ModelBinding(dict))
    if info["finalized"] is not True:
        raise ValueError("確定済みであることを確認できません")

    metadata = ObjectRepository(model=dict, base_directory=archive)

    # 確定情報を読み取ってから、パスをプロセス内の参照専用集合へ登録する。
    # Storage.select/initialize/editは使わず、Repositoryがこの登録を見て本体を読取専用で開く。
    # 登録先はread_only_inputs._inputsという、このプロセス内の集合である。
    # Repositoryのloadはread_only_inputで登録を見て、本体だけを読取専用で開く。
    # saveはguard_path_changeが同じ集合を照合して拒否する。他端末の書込みを止める登録ではない。
    register_path_read_only(archive)
    print("[5] 確定済み工事はStorageを作らず参照。ログインだけは共通sharedで保持")
    with hold_login_lock(shared, "viewer"):
        values = RowsRepository(model=dict, base_directory=archive).load("config/summary.jsonl")
        assert len(values) == 5

        try:
            # 参照専用登録が実際に効いているか、あえて保存を試す。
            # overwrite=Trueでも登録は無視されず、管理用.lockの作成や本体変更の前に拒否される。
            metadata.save("config/info.yaml", {"finalized": False}, overwrite=True)
        except ReadOnlyInputError:
            print("    メモリの参照専用登録をguard_path_changeが照合し、誤保存を拒否")
        else:
            raise AssertionError("参照専用の工事へ保存できました")

    # 読込と意図的な保存失敗を経ても、元の全ファイルの名前・bytesが同じであることを確認する。
    # storage.jsonも作られていないため、参照のためにStorageを初期化していないことが分かる。
    assert snapshot(archive) == before
    assert not (archive / "storage.json").exists()
    print("    参照前後で対象側のファイル構成・内容は不変")


def run(directory: Path):
    """ 元のdebug_test_dataをコピーした場所だけへ結果を作る。
    """
    if directory.exists():
        raise FileExistsError(f"既存フォルダへは出力しません: {directory}")

    shutil.copytree(SAMPLES, directory)
    project, shared = show_editing(directory)
    show_archive(directory, project, shared)
    print(f"サンプルの配置先: {directory}")


def main():
    """ 通常は一時フォルダで完結し、--outputで新規フォルダへ結果を残せる。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="結果を残す新規フォルダ。既存フォルダには書き込まない")
    arguments = parser.parse_args()

    if arguments.output is not None:
        run(arguments.output)
    else:
        with TemporaryDirectory(prefix="project-storage-") as temporary:
            run(Path(temporary) / "server")


if __name__ == "__main__":
    main()
