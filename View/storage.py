""" 共通データ保存先の設定・規約移行と、残存ガードの清掃を提供する。
"""
import argparse
from pathlib import Path

from UseCase.storage import LockCleanupReport, cleanup_storage, configure_storage


def show_cleanup(
    phase: str,
    report: LockCleanupReport,
    *,
    always: bool = False,
):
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
    parser = argparse.ArgumentParser(description="データ保存先の設定・移行・ガード清掃")
    parser.add_argument("directory", type=Path, help="全利用者が参照するデータ保存先")

    # 保存領域の移行と清掃を同時指定させず、利用者が選んだ保守操作を一つに確定する。
    operation = parser.add_mutually_exclusive_group()
    operation.add_argument("--upgrade", action="store_true", help="全クライアント停止後に旧管理規約を移行")
    operation.add_argument("--cleanup", action="store_true", help="既存領域の未使用ガードを清掃し、残存理由を表示")
    arguments = parser.parse_args()
    try:
        if arguments.cleanup:
            report = cleanup_storage(arguments.directory)
            show_cleanup("maintenance", report, always=True)
            if report.remaining:
                raise SystemExit(1)
            return
        root = configure_storage(arguments.directory, upgrade=arguments.upgrade)
        print(f"データ保存先: {root}")
        show_cleanup("setup", cleanup_storage(root))
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
