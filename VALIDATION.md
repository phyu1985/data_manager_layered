# 検証結果

2026-11-23、Windowsローカル / Python 3.12.14 / Portalocker 4.4.2で確認しました。今回の対象はデータグループの編集権、加工・解析後のinfo・進捗反映です。使い方は[グループの例](docs/BATCH_PREPARATION.md#データグループとinfo進捗)を参照してください。

## 今回の結果

| 確認 | 結果 |
|---|---|
| 既存pytest | 313件成功。新しいテストケースは追加していない |
| 実行例 | data_group / batch_preparation / application_sessionsが成功 |
| グループの排他 | 同一グループの二重取得を別プロセスでも拒否。別グループは同時利用可能 |
| 権利の寿命 | 強制引継ぎ後の操作拒否、通常終了・例外・取消時の解放を確認 |
| 管理情報 | info反映失敗後も保存データを維持。再加工せず再反映し、他対象・管理者メモを保持 |
| 進捗 | 加工失敗とinfo反映待ちを区別。進捗の完了書込に失敗しても保存結果を巻き戻さない |
| 型検査 | 全体は既存52件、警告0。変更前と指摘内容は同じで、今回の追加箇所は0件 |
| 負の型テスト | 3・3・2・2・2件のreportArgumentTypeを確認 |
| 資料 | 現行資料のリンクとPythonコード例の構文を確認 |
| 保管資料 | check_release.pyで227ファイルのハッシュと公開不要ファイルの除外を確認 |

型検査全体は成功していません。既存のExcel関連などの指摘は今回の変更と分けています。負の型テストは、誤入力を拒否する型エラーが指定件数出ることを成功条件とします。

## 確認の境界

- グループの全操作はDataGroupUseCase.openを通す前提です。Storage自体へ親子フォルダの自動競合判定は追加していません。
- 編集権の保持は複数ファイルの一括トランザクションではありません。途中失敗は保存済みデータを再読して確認します。
- 実SMB・Linux接続、切断時の競合、実GUIとの接続、DB反映は未検証です。
- info・進捗のモデルは例です。集約のキーはdataからの相対パスで、実運用での安定IDは別途定めます。

従来の暗号化・版変換・CSV等の全形式を今回すべて再実行したわけではありません。個別の制約は[制約と未対応事項](docs/LIMITATIONS.md)、実行方法は[実行例一覧](docs/EXAMPLE_CLASS_MAP.md)へ集約しています。

## 再確認するコマンド

requirements-dev.txtを導入し、プロジェクト直下で実行します。Windowsの子プロセス出力はUTF-8へ統一して検証しました。

```powershell
python -m pytest -q
pyright
python tools/check_negative_types.py
python tools/check_release.py
python -m examples.data_group outputs/data-group
```

referenceは変更していません。
