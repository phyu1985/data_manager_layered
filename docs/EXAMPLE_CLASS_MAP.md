# 実行例一覧

プロジェクト直下で`python -m ...`を実行します。入口は37個です。出力先を指定する例には未作成のディレクトリを使ってください。変更した設定・版を追うときは、表のソースを読むと接続箇所を確認できます。

CSV・JSONL・YAMLは基本依存、DataFrameはrequirements-pandas.txt、HDF5はrequirements-hdf5.txt、暗号化はrequirements-encryption.txt、Excelはrequirements-excel.txt、PySide6はrequirements-gui.txtが必要です。下表を一通り動かすなら追加依存も導入します。

| サンプル | 確認すること | 実行コマンド |
|---|---|---|
| [workflow](../examples/workflow.py) | 加工→解析→再解析→帳票 | `python -m examples.workflow outputs/class-map/workflow --excel` |
| [pyside_analysis_session](../examples/pyside_analysis_session.py) | PySide6の画面切替と編集権の維持 | `python -m examples.pyside_analysis_session` |
| [storage_locks](../examples/storage_locks.py) | Storage単体の初期設定・競合・清掃・移行 | `python -m examples.storage_locks outputs/class-map/storage-locks` |
| [shared_editing](../examples/shared_editing.py) | 編集権と強制引継ぎ | `python -m examples.shared_editing outputs/class-map/shared-editing` |
| [analysis_layouts](../examples/analysis_layouts.py) | システム別の保存レイアウト | `python -m examples.analysis_layouts outputs/class-map/analysis-layouts` |
| [analysis_bundle](../examples/analysis_bundle) | 8ファイルをFilesへ集約 | `python -m examples.analysis_bundle outputs/class-map/analysis-bundle` |
| [application_services](../examples/application_services.py) | 旧FileServiceの組合せ | `python -m examples.application_services outputs/class-map/application-services` |
| [formats](../examples/formats.py) | 基本形式の読書き | `python -m examples.formats` |
| [metadata](../examples/metadata.py) | メタ付きRowsDocument | `python -m examples.metadata outputs/class-map/metadata` |
| [repository_interfaces](../examples/repository_interfaces.py) | 通常・版付きの共通操作 | `python -m examples.repository_interfaces outputs/class-map/repository-interfaces` |
| [frame_reader](../examples/frame_reader.py) | 行一覧をDataFrameへ | `python -m examples.frame_reader outputs/class-map/frame-reader` |
| [csv_layouts](../examples/csv_layouts.py) | a〜gのメタ・列名・列数 | `python -m examples.csv_layouts outputs/class-map/csv-layouts --pattern all` |
| [csv_comments](../examples/csv_comments.py) | i〜i5のコメントと列名 | `python -m examples.csv_comments` |
| [csv_k](../examples/csv_k.py) | 連結版キーと固定ヘッダ | `python -m examples.csv_k outputs/class-map/csv-k` |
| [csv_l](../examples/csv_l.py) | セル先頭の空白と引用 | `python -m examples.csv_l` |
| [two_table_csv](../examples/two_table_csv.py) | AA / AAAの上下二段表 | `python -m examples.two_table_csv outputs/class-map/two-table-csv --pattern all` |
| [number_count_csv](../examples/number_count_csv.py) | j.csvと混在JSONL、末尾Flag | `python -m examples.number_count_csv outputs/class-map/number-count-csv` |
| [versioned_csv](../examples/versioned_csv.py) | CSV→JSONLの版変換 | `python -m examples.versioned_csv outputs/class-map/versioned-csv` |
| [format_options](../examples/format_options.py) | JSONL・KV・BlockRowsの設定 | `python -m examples.format_options outputs/class-map/format-options` |
| [text_headers](../examples/text_headers.py) | コメントヘッダの取り込み | `python -m examples.text_headers outputs/class-map/text-headers` |
| [block_start_markers](../examples/block_start_markers.py) | 先頭マーカー・0件のBlockRows | `python -m examples.block_start_markers outputs/class-map/block-start-markers` |
| [extended_formats](../examples/extended_formats.py) | 専用形式・位置指定テキスト | `python -m examples.extended_formats outputs/class-map/extended-formats --pandas` |
| [versioned_codecs](../examples/versioned_codecs.py) | 現在モデルとcodec | `python -m examples.versioned_codecs outputs/class-map/versioned-codecs` |
| [versioned_object](../examples/versioned_object.py) | Objectの版変換とテンプレート | `python -m examples.versioned_object outputs/class-map/versioned-object` |
| [versioned_rows](../examples/versioned_rows.py) | Rowsのメタと本文のcast | `python -m examples.versioned_rows outputs/class-map/versioned-rows` |
| [versioned_block_rows](../examples/versioned_block_rows.py) | BlockRows→JSONL、単一・混在モデル | `python -m examples.versioned_block_rows outputs/class-map/versioned-block-rows` |
| [version_key_names](../examples/version_key_names.py) | configとversionの切替 | `python -m examples.version_key_names outputs/class-map/version-key-names` |
| [yaml_rows](../examples/yaml_rows.py) | YAML一覧・メタ・版変換 | `python -m examples.yaml_rows outputs/class-map/yaml-rows` |
| [versioned_files](../examples/versioned_files.py) | 旧FileServiceと版付きRepository | `python -m examples.versioned_files outputs/class-map/versioned-files` |
| [retained_values](../examples/retained_values.py) | 通常Objectの維持項目出力 | `python -m examples.retained_values outputs/class-map/retained-values` |
| [array_waveform](../examples/array_waveform.py) | 配列・バイナリ波形・HDF5 | `python -m examples.array_waveform outputs/class-map/array-waveform` |
| [excel_reports](../examples/excel_reports.py) | レポート行からExcel出力 | `python -m examples.excel_reports` |
| [hdf5_rows](../examples/hdf5_rows.py) | HDF5の列・メタ・範囲読込 | `python -m examples.hdf5_rows outputs/class-map/hdf5-rows` |
| [application_sessions](../examples/application_sessions.py) | ログイン・作業状態・Files・Presets | `python -m examples.application_sessions outputs/class-map/application-sessions` |
| [encrypted_editing](../examples/encrypted_editing.py) | 暗号化・版変換・外部編集と再試行 | `python -m examples.encrypted_editing outputs/class-map/encrypted-editing` |
| [batch_preparation](../examples/batch_preparation.py) | 一つのFiles・複数Session・選択と逐次加工 | `python -m examples.batch_preparation outputs/class-map/batch-preparation` |
| [data_group](../examples/data_group.py) | グループの編集権・infoと進捗・再反映 | `python -m examples.data_group outputs/class-map/data-group` |

formats / excel_reportsはそれぞれoutputs配下の決まった保存先を使います。csv_comments / csv_lは入力例の読込確認が中心です。storage_locks / application_sessionsは引数を省くと一時領域で動作し、終了時に削除します。

## クラスから探す

| 関心 | 読む入口 |
|---|---|
| ObjectRepository / RowsRepository | [基本形式](../examples/formats.py)、[共通操作](../examples/repository_interfaces.py) |
| Versioned…Repository / codec | [Object](../examples/versioned_object.py)、[Rows](../examples/versioned_rows.py)、[codec](../examples/versioned_codecs.py) |
| AnalysisFiles / AnalysisWorkspace | [全工程](../examples/workflow.py)、[8ファイル構成](../examples/analysis_bundle) |
| AppContext / Session / Editor | [画面をまたぐ状態](../examples/application_sessions.py) |
| Storage / EditSession | [ガードと清掃](../examples/storage_locks.py)、[強制引継ぎ](../examples/shared_editing.py) |

責務は[設計](ARCHITECTURE.md)、ファイルの所在は[配置](FILE_LAYOUT.md)、個別設定は[形式一覧](FORMATS.md)を参照してください。
