""" 共通データ保存先の設定・確定・規約移行と、残存ガードの清掃を提供する。
"""
import argparse
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from portalocker.exceptions import LockException

from UseCase.storage import (
    LockCleanupReport,
    cleanup_storage,
    cleanup_storage_finalization_guard,
    configure_storage,
    set_storage_finalized,
    storage_finalized_ancestor,
)


def show_cleanup(phase: str, report: LockCleanupReport, *, always: bool = False):
    """ 使用中・失敗・対象外を区別し、清掃が必要だった場合の結果を表示する。
    """
    if not always and not report.removed and not report.remaining:
        return
    label = {"startup": "開始時", "shutdown": "終了時", "maintenance": "保守", "setup": "設定後"}.get(phase, phase)
    print(f"ロック清掃（{label}）: 削除{len(report.removed)}件、残存{len(report.remaining)}件")
    kinds = {"busy": "使用中", "error": "失敗", "unsafe": "対象外"}
    for issue in report.remaining:
        print(f"  {kinds[issue.kind]}: {issue.path} / {issue.reason}")


def main():
    """ 保存先の設定または保守操作を選び、清掃の結果を表示する。
    """
    parser = argparse.ArgumentParser(description="データ保存先の設定・確定・移行・ガード清掃")
    parser.add_argument("directory", type=Path, nargs="?", help="全利用者が参照するデータ保存先。省略時は一時領域")

    # 確定や移行を含め、利用者が選んだ操作を一つだけ実行する。
    operation = parser.add_mutually_exclusive_group()
    operation.add_argument("--upgrade", action="store_true", help="全クライアント停止後に旧管理規約を移行")
    operation.add_argument("--control-directory", type=Path, help="初期設定する管理フォルダの相対パス")
    operation.add_argument("--cleanup", action="store_true", help="既存領域の未使用ガードを清掃し、残存理由を表示")
    operation.add_argument("--cleanup-finalization-guard", action="store_true", help="全クライアント停止中に確定用ガードを削除")
    operation.add_argument("--finalize", action="store_true", help="指定フォルダと配下をアプリで読み取り専用にする")
    operation.add_argument("--unfinalize", action="store_true", help="指定フォルダ自身の確定を解除する")
    operation.add_argument("--finalized-status", action="store_true", help="指定先を読み取り専用にしているフォルダを表示する")
    arguments = parser.parse_args()
    demo = arguments.directory is None
    finalization = arguments.finalize or arguments.unfinalize or arguments.finalized_status
    cleanup = arguments.cleanup or arguments.cleanup_finalization_guard
    if demo and (cleanup or arguments.upgrade or finalization):
        parser.error("この操作には対象の保存先を指定してください")

    # 通常設定は一時領域でも同じ経路を通す。既存領域の保守には対象を明示する。
    try:
        with ExitStack() as stack:
            directory = arguments.directory
            if directory is None:
                temporary = stack.enter_context(TemporaryDirectory(prefix="dml-"))
                directory = Path(temporary) / "storage"
                print("一時領域で保存先の設定を試します。")

            if finalization:
                if arguments.finalize or arguments.unfinalize:
                    set_storage_finalized(directory, finalized=arguments.finalize)
                ancestor = storage_finalized_ancestor(directory)
                print(f"読み取り専用: 確定フォルダ={ancestor}" if ancestor is not None else f"書込み可能: {directory.resolve()}")
                return

            if cleanup:
                report = (
                    cleanup_storage_finalization_guard(directory) if arguments.cleanup_finalization_guard
                    else cleanup_storage(directory)
                )
                show_cleanup("maintenance", report, always=True)
                if report.remaining:
                    raise SystemExit(1)
                return

            root = configure_storage(
                directory,
                upgrade=arguments.upgrade,
                control_directory=arguments.control_directory,
            )
            print(f"データ保存先: {root}")
            show_cleanup("setup", cleanup_storage(root), always=demo)
    except (OSError, ValueError, LockException) as error:
        parser.error(str(error))

    if demo:
        print("一時領域を片付けました。")


if __name__ == "__main__":
    main()
