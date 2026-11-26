# 実行例一覧

プロジェクト直下で`python -m ...`を実行します。表にはCLI実行例と、Viewから起動するPySide6の実行例を載せています。出力先を指定する例には未作成のディレクトリを使ってください。変更した設定・版を追うときは、表のソースを読むと接続箇所を確認できます。

CSV・JSONL・YAMLは基本依存、DataFrameはrequirements-pandas.txt、HDF5はrequirements-hdf5.txt、暗号化はrequirements-encryption.txt、Excelはrequirements-excel.txt、PySide6はrequirements-gui.txtが必要です。下表を一通り動かすなら追加依存も導入します。

| サンプル | 確認すること | 実行コマンド |
|---|---|---|
| [workflow](../examples/workflow.py) | 加工・条件変更・外部反映・帳票の結果を再読して確認 | `python -m examples.workflow` |
| [gui_examples](../View/gui_examples.py) | 解析の比較、一覧からの対象選択、管理情報の再反映 | `python -m View.gui_examples` |
| [session_flow_gui](../View/session_flow_gui.py) | PySide6でログインを保持し、画面遷移・ログアウト前後で二重ログインを確認 | `python -m View.session_flow_gui` |
| [analysis_session](../View/analysis_session.py) | PySide6の画面切替と編集権の維持 | `python -m View.analysis_session` |
| [storage_locks](../examples/storage_locks.py) | Storage単体の初期設定・競合・清掃・移行 | `python -m examples.storage_locks` |
| [shared_editing](../examples/shared_editing.py) | 編集権と強制引継ぎ | `python -m examples.shared_editing` |
| [analysis_layouts](../examples/analysis_layouts.py) | システム別の保存レイアウト | `python -m examples.analysis_layouts` |
| [analysis_bundle](../examples/analysis_bundle) | 8ファイルをFilesへ集約 | `python -m examples.analysis_bundle` |
| [application_services](../examples/application_services.py) | 旧FileServiceの組合せ | `python -m examples.application_services` |
| [formats](../examples/formats.py) | 基本形式の読書き | `python -m examples.formats` |
| [metadata](../examples/metadata.py) | メタ付きRowsDocument | `python -m examples.metadata` |
| [repository_interfaces](../examples/repository_interfaces.py) | 通常・版付きの共通操作 | `python -m examples.repository_interfaces` |
| [frame_reader](../examples/frame_reader.py) | 行一覧をDataFrameへ | `python -m examples.frame_reader` |
| [csv_layouts](../examples/csv_layouts.py) | a〜gのメタ・列名・列数 | `python -m examples.csv_layouts` |
| [csv_comments](../examples/csv_comments.py) | i〜i5のコメントと列名 | `python -m examples.csv_comments` |
| [csv_k](../examples/csv_k.py) | 連結版キーと固定ヘッダ | `python -m examples.csv_k` |
| [csv_l](../examples/csv_l.py) | セル先頭の空白と引用 | `python -m examples.csv_l` |
| [two_table_csv](../examples/two_table_csv.py) | AA / AAAの上下二段表 | `python -m examples.two_table_csv` |
| [number_count_csv](../examples/number_count_csv.py) | j.csvと混在JSONL、末尾Flag | `python -m examples.number_count_csv` |
| [versioned_csv](../examples/versioned_csv.py) | CSV→JSONLの版変換 | `python -m examples.versioned_csv` |
| [format_options](../examples/format_options.py) | JSONL・KV・BlockRowsの設定 | `python -m examples.format_options` |
| [text_headers](../examples/text_headers.py) | コメントヘッダの取り込み | `python -m examples.text_headers` |
| [block_start_markers](../examples/block_start_markers.py) | 先頭マーカー・0件のBlockRows | `python -m examples.block_start_markers` |
| [extended_formats](../examples/extended_formats.py) | 専用形式・位置指定テキスト | `python -m examples.extended_formats` |
| [versioned_codecs](../examples/versioned_codecs.py) | 現在モデルとcodec | `python -m examples.versioned_codecs` |
| [versioned_object](../examples/versioned_object.py) | Objectの版変換とテンプレート | `python -m examples.versioned_object` |
| [versioned_rows](../examples/versioned_rows.py) | Rowsのメタと本文のcast | `python -m examples.versioned_rows` |
| [versioned_block_rows](../examples/versioned_block_rows.py) | BlockRows→JSONL、単一・混在モデル | `python -m examples.versioned_block_rows` |
| [version_key_names](../examples/version_key_names.py) | configとversionの切替 | `python -m examples.version_key_names` |
| [yaml_rows](../examples/yaml_rows.py) | YAML一覧・メタ・版変換 | `python -m examples.yaml_rows` |
| [versioned_files](../examples/versioned_files.py) | 旧FileServiceと版付きRepository | `python -m examples.versioned_files` |
| [retained_values](../examples/retained_values.py) | 通常Objectの維持項目出力 | `python -m examples.retained_values` |
| [array_waveform](../examples/array_waveform.py) | 配列・バイナリ波形・HDF5 | `python -m examples.array_waveform` |
| [excel_reports](../examples/excel_reports.py) | レポート行からExcel出力 | `python -m examples.excel_reports` |
| [hdf5_rows](../examples/hdf5_rows.py) | HDF5の列・メタ・範囲読込 | `python -m examples.hdf5_rows` |
| [application_sessions](../examples/application_sessions.py) | ログイン・作業状態・Files・Presets | `python -m examples.application_sessions` |
| [encrypted_editing](../examples/encrypted_editing.py) | 暗号化・版変換・外部編集と再試行 | `python -m examples.encrypted_editing` |
| [batch_preparation](../examples/batch_preparation.py) | 一つのFiles・複数Session・選択と逐次加工 | `python -m examples.batch_preparation` |
| [data_group](../examples/data_group.py) | グループの編集権・infoと進捗・再反映 | `python -m examples.data_group` |

コマンドは引数なしで実行できます。出力を生成する例は一時フォルダを使い、終了時に片付けます。結果を残す場合は、たとえば `python -m examples.shared_editing outputs/shared-editing` のように出力先を指定します。追加オプションは各コマンドの `--help` で確認できます。

## クラスから探す

| 関心 | 読む入口 |
|---|---|
| ObjectRepository / RowsRepository | [基本形式](../examples/formats.py)、[共通操作](../examples/repository_interfaces.py) |
| Versioned…Repository / codec | [Object](../examples/versioned_object.py)、[Rows](../examples/versioned_rows.py)、[codec](../examples/versioned_codecs.py) |
| AnalysisFiles / AnalysisWorkspace | [全工程](../examples/workflow.py)、[8ファイル構成](../examples/analysis_bundle) |
| AppContext / Session / Editor | [画面をまたぐ状態](../examples/application_sessions.py) |
| Storage / EditSession | [ガードと清掃](../examples/storage_locks.py)、[強制引継ぎ](../examples/shared_editing.py) |

責務は[設計](ARCHITECTURE.md)、ファイルの所在は[配置](FILE_LAYOUT.md)、個別設定は[形式一覧](FORMATS.md)を参照してください。
