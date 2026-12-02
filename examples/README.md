# 実行例の選び方

プロジェクト直下でpython -mを使います。依存の導入は[ルートREADME](../README.md)、全入口のコマンドと主要クラスは[対応表](../docs/EXAMPLE_CLASS_MAP.md)に集約しています。

| 最初に確認すること | 例 |
|---|---|
| UseCaseの全工程と初回・再解析の戻り値 | `python -m View.end_to_end` |
| UseCaseの結果と、保存・外部反映・帳票の再読 | `python -m examples.workflow` |
| グループの編集権・info・進捗 | python -m examples.data_group |
| 複数対象のSession・選択・逐次加工 | python -m examples.batch_preparation |
| AppContext / Session / Files | python -m examples.application_sessions |
| 二件だけで読込・選択・逐次加工を画面で確認 | `python -m View.batch_preparation` |
| PySide6の画面をまたぐログインと同一IDの競合 | `python -m View.session_flow_gui` |
| PySide6の画面をまたぐ編集権 | `python -m View.analysis_session` |
| 通常Repositoryの各形式 | python -m examples.formats |
| メタ付き文書 | python -m examples.metadata |
| 版変換とcodec | python -m examples.versioned_codecs |
| CSVの変則入力 | csv_layouts / csv_comments / csv_l / two_table_csv / number_count_csv |
| 工事の確定状況・作業者・ログイン状況の一覧 | `python -m View.storage_dashboard` |
| Storage単体のAPI・編集競合・清掃 | `python -m examples.storage_locks` |
| Storageのガード、所有者JSON、工事・グループの確定を画面で確認 | `python -m examples.storage_locks --gui` |
| 配列・波形・HDF5 | array_waveform / hdf5_rows |
| デバッグ表示の字下げ・モデル表・配列の省略・ログ | `python -m examples.rich_print` |

## 逐次加工を画面で試す

```powershell
python -m pip install -r requirements-gui.txt
python -m View.batch_preparation
```

操作は「一覧を読む」→「対象を決める」→「次の一件を加工して保存」の順である。入力と加工結果を同じ表で比較できる。正常な二対象だけを用意し、失敗や外部更新は混ぜない。詳しい対応は[逐次加工の説明](../docs/BATCH_PREPARATION.md#まず画面で基本の流れを確認する)を参照する。

引数なしでは一時領域を使い、画面終了後に片付ける。結果を残す場合は `python -m View.batch_preparation outputs/batch-basic` のように新規フォルダを指定する。ログイン・編集権・Storageの観察は、上表の各専用画面を使う。

## 出力を確認する

- 出力先を受け取る例は未作成のフォルダを指定する。再実行は別名を使う。
- 引数なしで実行できる。出力を生成する例は一時フォルダを使い、終了時に片付ける。
- 結果を残すには `python -m examples.excel_reports outputs/excel` のように新規出力先を指定する。
- sample_outputsは[出力見本](../sample_outputs)で、機密データや実運用の管理情報は含めない。

共有領域の.lockは処理中だけguardsへ作られます。異常終了後の扱いは[共有編集](../docs/SHARED_EDITING.md)へ。
独自波形の境界・暗号化や社内形式は架空例です。実仕様への対応を示すものではありません。
