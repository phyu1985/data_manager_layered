""" 外部編集ボタンの処理を模擬するCLI。利用者一覧の編集・参照を受け付ける。
"""
import argparse
from getpass import getpass
from pathlib import Path

from UseCase.account_editing import AccountEditor, AccountEditValidationError
from UseCase.external_editing import view_text


def main():
    """ メモ帳での保存後に完了を受け取り、検証エラーなら編集へ戻る。
    """
    parser = argparse.ArgumentParser(description="暗号化されたuser.csvを外部エディタで編集・参照")
    parser.add_argument("directory", type=Path, help="共有保存領域内のuser.csvがあるフォルダ")
    parser.add_argument("--editor", nargs=argparse.REMAINDER, help="末尾にエディタの実行ファイルと引数。Windows既定はメモ帳")
    parser.add_argument("--force", action="store_true", help="所有者確認後の明示的な編集権引継ぎ")
    parser.add_argument("--read-only", action="store_true", help="読み取り専用の一時コピーを表示")
    arguments = parser.parse_args()
    if arguments.read_only and arguments.force:
        parser.error("--read-only と --force は同時に指定できません")
    password = getpass("ファイルのパスワード: ")

    if arguments.read_only:
        with view_text(arguments.directory / "user.csv", encrypted=True, password=password) as viewer:
            viewer.launch(arguments.editor)
            input("エディタを閉じてからEnterを押してください。")
        return

    # 編集開始：共有の編集権を取り、復号した一時CSVと操作窓口を用意する。
    # このwithは完了・取消まで維持する。抜けると一時CSVを削除し、編集権を解放する。
    with AccountEditor.open(arguments.directory, password=password, force=arguments.force) as editor:
        # 準備済みの一時CSVをエディタで開く。起動するだけで、自動的な反映は行わない。
        editor.launch(arguments.editor)
        print("エディタで保存して閉じてから完了を選んでください。")
        while True:
            action = input("[完了: Enter / 再度開く: open / 取消: cancel] ").strip().lower()
            if action == "cancel":
                # applyを呼ばずにwithを抜けるため、元ファイルを変えずに後始末する。
                print("変更を反映せず終了しました。")
                return
            if action == "open":
                editor.launch(arguments.editor)
                continue
            if action:
                continue

            try:
                # 完了操作：CSV・利用者一覧を検証し、問題がなければ原文を再暗号化して保存する。
                users = editor.apply()
            except AccountEditValidationError as error:
                # withを抜けずに待つので、同じ一時CSVを修正して再度完了を選べる。
                print(f"反映できません: {error}")
                print("内容を修正して保存し、再度完了を選んでください。")
                continue

            print(f"検証した{len(users)}人の一覧を暗号化して保存しました。")
            return


if __name__ == "__main__":
    main()
