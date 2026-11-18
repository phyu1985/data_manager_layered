# 検証結果

2026-11-19、Windowsローカル / Python 3.12.14 / Portalocker 4.4.2で確認しました。今回はコードの可読性と現行資料の整理が中心で、公開API・保存仕様は変えていません。過去の検証経緯を重ねず、現在の結果をここへ集約します。

## 今回の結果

| 確認 | 結果 |
|---|---|
| 既存pytest | 313件成功。新しいケースは追加していない |
| 実行例 | 33入口すべて成功。csv_lも一覧へ追加 |
| 本体 | main.pyのCSV帳票・Excel帳票の2経路が成功 |
| 負の型テスト | 3・3・2・2・2件のreportArgumentTypeを確認 |
| 全体のPyright | 既存49件。変更前と指摘位置・内容は同じ、警告0 |
| 現行Markdown | ファイルリンク・見出しリンク・Pythonコード例の構文を確認 |
| 保管資料 | check_release.pyで227ファイルのハッシュと公開不要ファイルの除外を確認 |

Pyrightは全体が成功した状態ではありません。既存のExcel / pandas関連の指摘が残ります。負の型テストは、誤入力を拒否する型エラーが指定件数出ることを成功条件とします。

Windowsの子プロセス出力はUTF-8へ統一して確認しました。最初の実行ではUTF-8出力をcp932として読む環境差で2件が失敗し、設定を揃えた再実行で313件が通過しています。製品の処理を変更して回避したものではありません。

## 確認した動作

- 通常・版付きの読書き、メタと本文のcast、旧版の別名出力、YAMLテンプレートと維持項目。
- CSVの各入力例、BlockRowsの先頭マーカーと0件、JSONLの型名、YAML一覧、HDF5の入れ子・範囲読取。
- 共有編集・強制引継ぎ・一時ガード清掃、Sessionの受け渡しと再読比較による差分保存。
- 配列圧縮、架空の波形V0とHDF5 V1、加工→解析→再解析→各帳票。

## 再確認するコマンド

プロジェクト直下でrequirements-dev.txtを導入して実行します。

```powershell
python -m pytest -q
pyright
python tools/check_negative_types.py
python tools/check_release.py
```

個別の実行コマンドは[実行例一覧](docs/EXAMPLE_CLASS_MAP.md)へ集約しています。

実SMB・Linux・切断時の競合、実認証・GUI・DB接続、非公開の波形仕様は未検証です。Windowsで深い保存パスを使う場合の制約も含め、[制約と未対応事項](docs/LIMITATIONS.md)を参照してください。referenceは変更していません。
