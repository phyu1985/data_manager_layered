# 実行例の選び方

プロジェクト直下でpython -mを使います。依存の導入は[ルートREADME](../README.md)、全入口のコマンドと主要クラスは[対応表](../docs/EXAMPLE_CLASS_MAP.md)に集約しています。

| 最初に確認すること | 例 |
|---|---|
| 加工・解析・再解析・帳票 | python main.py outputs/run01 |
| グループの編集権・info・進捗 | python -m examples.data_group outputs/data-group |
| 複数対象のSession・選択・逐次加工 | python -m examples.batch_preparation outputs/batch-preparation |
| AppContext / Session / Files | python -m examples.application_sessions outputs/session-run |
| PySide6の画面をまたぐ編集権 | `python -m examples.pyside_analysis_session` |
| 通常Repositoryの各形式 | python -m examples.formats |
| メタ付き文書 | python -m examples.metadata outputs/metadata |
| 版変換とcodec | python -m examples.versioned_codecs outputs/codecs |
| CSVの変則入力 | csv_layouts / csv_comments / csv_l / two_table_csv / number_count_csv |
| Storage単体のAPI・編集競合・清掃 | `python -m examples.storage_locks` |
| 配列・波形・HDF5 | array_waveform / hdf5_rows |

## 出力を確認する

- 出力先を受け取る例は未作成のフォルダを指定する。再実行は別名を使う。
- 引数なしで一時フォルダを使う例は、終了時にサンプル全体を削除する。結果を残すには対応表の出力先付きコマンドを使う。
- formatsはoutputs/formats、excel_reportsはoutputs/excelへ出力する。
- sample_outputsは[出力見本](../sample_outputs)で、機密データや実運用の管理情報は含めない。

共有領域の.lockは処理中だけguardsへ作られます。異常終了後の扱いは[共有編集](../docs/SHARED_EDITING.md)へ。
独自波形の境界・暗号化や社内形式は架空例です。実仕様への対応を示すものではありません。
