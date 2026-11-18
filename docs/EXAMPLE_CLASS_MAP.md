# 実行例とクラスの対応表

現行のexamplesにある実行入口30個と、主に動作を確認できるクラスを対応付けています。クラス名のリンクは定義ファイル、example名のリンクは実行例のソースを開きます。

## 実行前の準備

すべて`data_manager_layered`のルートで実行します。外部依存は[ルートREADME](../README.md)の手順で準備してください。`requirements-dev.txt`ならExcel・pandas・HDF5を含みます。基本依存だけで使う場合は、各行の追加依存の条件を確認してください。

`outputs/class-map/...`は新規出力先の例です。既存の結果を上書きしないサンプルが多いため、再実行は別名の新規フォルダを指定します。`formats`と`excel_reports`は固定出力先を使います。実データ用のフォルダで実験しないでください。

クラス欄には、直接生成するクラスに加え、ファクトリーの戻り値、文書モデル、例外、内部委譲によって確認する主要クラスを含めています。各行は記載した操作の確認範囲です。単なるimportを動作確認済みの根拠にはしていません。`Settings`や`Reading`など例内だけのモデルは、必要なもの以外を省略しています。

## 最初に見る実行例

| 確認したいこと | 実行例 |
|---|---|
| Repositoryの基本的な保存・読込み | [formats](../examples/formats.py) |
| CSV/JSONLのメタと本文を一緒に扱う | [metadata](../examples/metadata.py) |
| Object/Rowsの版変換とcodecの組立て | [versioned_codecs](../examples/versioned_codecs.py) |
| 保存先・.lockのJSON情報・終了時の削除 | [storage_locks](../examples/storage_locks.py) |
| 編集権の競合と強制引継ぎ | [shared_editing](../examples/shared_editing.py) |
| 本体AnalysisFilesの配置切替 | [analysis_layouts](../examples/analysis_layouts.py) |
| 配列圧縮・型付き波形の版変換 | [array_waveform](../examples/array_waveform.py) |
| Excel帳票のコード方式とテンプレート方式 | [excel_reports](../examples/excel_reports.py) |

## 解析一式・共有編集・用途別の窓口

| example | 実行コマンド | 主なクラス | 確認できる動作・条件 |
|---|---|---|---|
| [workflow](../examples/workflow.py) | `python -m examples.workflow outputs/class-map/workflow --excel` | [AnalysisWorkspace](../UseCase/analysis.py)、[ExternalUpdater](../UseCase/external_updates.py)、[ReportRepository](../DataManager/report_repository.py)、[FileWriter](../DataManager/services.py)、[AnalysisPresets](../Domain/models.py)、[ProcessingPresets](../Domain/models.py) | 旧設定→加工→保存→設定編集→V2別名出力→外部集約の再更新→CSV/JSONL/Excel帳票。`--excel`はExcel依存が必要。外部反映の失敗処理を読む入口にもなる |
| [storage_locks](../examples/storage_locks.py) | `python -m examples.storage_locks` | [Storage](../DataManager/storage.py)、[LockInfo](../DataManager/file_io.py)、[EditorInfo](../DataManager/storage.py)、[EditSession](../DataManager/storage.py)、[AnalysisWorkspace](../UseCase/analysis.py)、[ObjectRepository](../DataManager/repositories.py)、[RowsRepository](../DataManager/repositories.py) | 単独読込み・保存・追記、共通保存先、取得者JSON、二重編集拒否、通常/例外時の削除。引数なしは一時領域を全削除。`outputs/class-map/storage-locks`を追加すると結果保持 |
| [shared_editing](../examples/shared_editing.py) | `python -m examples.shared_editing outputs/class-map/shared-editing` | [Storage](../DataManager/storage.py)、[EditSession](../DataManager/storage.py)、[EditorInfo](../DataManager/storage.py)、[AnalysisWorkspace](../UseCase/analysis.py)、[EditConflictError](../DataManager/storage.py)、[EditRevokedError](../DataManager/storage.py) | 別Workspaceによる編集競合、`force=True`の引継ぎ、失効した旧セッションの保存拒否、新所有者情報の保護。SMB実機検証ではなくローカルの例 |
| [analysis_layouts](../examples/analysis_layouts.py) | `python -m examples.analysis_layouts outputs/class-map/analysis-layouts` | [AnalysisLayout](../DataManager/analysis_layout.py)、[AnalysisFiles](../DataManager/analysis_files.py)、[AnalysisDocument](../DataManager/analysis_files.py)、[AnalysisPresets](../Domain/models.py)、[SettingsDocument](../DataManager/settings_versions.py) | `create_analysis_folder`/`open_analysis_folder`経由で本体の2ファイル構成を確認。旧JSON/CSV配置→標準配置、維持項目、読取専用の移行元、既存保存先の拒否 |
| [analysis_bundle](../examples/analysis_bundle/__main__.py) | `python -m examples.analysis_bundle outputs/class-map/analysis-bundle` | [examples.analysis_bundle.files.AnalysisFiles](../examples/analysis_bundle/files.py)、[examples.analysis_bundle.models.Layout](../examples/analysis_bundle/models.py)、[examples.analysis_bundle.models.Presets](../examples/analysis_bundle/models.py)、[BinaryRepository](../DataManager/binary_repository.py)、[NpzArraySerializer](../DataManager/serializers/arrays.py)、[VersionedObjectRepository](../DataManager/versioning.py)、[Storage](../DataManager/storage.py) | サンプル独自の8ファイル構成。旧配置→新配置、NPZ圧縮、結果/履歴だけの更新、旧ファイルと変更対象外ファイルの保持。独立した新規保存先を使う |
| [application_services](../examples/application_services.py) | `python -m examples.application_services outputs/class-map/application-services` | [examples.application_services.ProjectFiles](../examples/application_services.py)、[FileService](../DataManager/services.py)、[RowsFileService](../DataManager/services.py)、[ObjectRepository](../DataManager/repositories.py)、[RowsRepository](../DataManager/repositories.py) | サンプルの`create_project_files`で設定・測定・イベントの窓口を組立て、固定パスでload/save。`FileService`内部の`FileReader`/`FileWriter`も経由する。Service系は互換APIの例 |

## 基本Repository・メタ情報・DataFrame

| example | 実行コマンド | 主なクラス | 確認できる動作・条件 |
|---|---|---|---|
| [formats](../examples/formats.py) | `python -m examples.formats` | [ObjectRepository](../DataManager/repositories.py)、[RowsRepository](../DataManager/repositories.py)、[WaveformRepository](../DataManager/waveform.py)、[WaveformOptions](../DataManager/waveform.py)、[WaveformHeader](../DataManager/waveform.py) | JSON/YAML/KV、CSV、混在モデルJSONL、JSONL追記、dict、合成バイナリ波形のload/peek。出力先は固定の`outputs/formats`。標準SerializerはRepository内部で選ばれる |
| [metadata](../examples/metadata.py) | `python -m examples.metadata outputs/class-map/metadata` | [RowsRepository](../DataManager/repositories.py)、[RowsDocument](../DataManager/documents.py)、[CsvSerializer](../DataManager/serializers/csv.py)、[CsvKeyValueHeaderOptions](../DataManager/serializers/csv_options.py)、[JsonlSerializer](../DataManager/serializers/jsonl.py) | 空行/マーカー/固定件数で区切るCSVヘッダとJSONLで、同じ文書のsave_document/load_document。メタ型は構築時の`metadata_model`で指定 |
| [repository_interfaces](../examples/repository_interfaces.py) | `python -m examples.repository_interfaces outputs/class-map/repository-interfaces` | [ObjectRepository](../DataManager/repositories.py)、[RowsRepository](../DataManager/repositories.py)、[VersionedObjectRepository](../DataManager/versioning.py)、[VersionedRowsRepository](../DataManager/versioning.py)、[FileService](../DataManager/services.py)、[RowsFileService](../DataManager/services.py)、[RowsFunctionCodec](../DataManager/version_codecs.py)、[ModelBinding](../DataManager/model_conversion.py) | 通常/版付きで共通の行・文書操作、tupleの保存、独自codec、形式設定、モデル検証エラー。`JsonlSerializer`の読取専用設定や`YamlRowsSerializer`の字下げも確認 |
| [frame_reader](../examples/frame_reader.py) | `python -m examples.frame_reader outputs/class-map/frame-reader` | [FrameReader](../DataManager/frames.py)、[RowsRepository](../DataManager/repositories.py) | CSV→DataFrame、列指定、nullableな`Float64`、欠損値。pandas依存が必要 |

## CSVの配置・コメント・複数表

| example | 実行コマンド | 主なクラス | 確認できる動作・条件 |
|---|---|---|---|
| [csv_layouts](../examples/csv_layouts.py) | `python -m examples.csv_layouts outputs/class-map/csv-layouts --pattern all` | [CsvSerializer](../DataManager/serializers/csv.py)、[CsvOptions](../DataManager/serializers/csv_options.py)、[CsvHeaderOptions](../DataManager/serializers/csv_options.py)、[CsvHeaderField](../DataManager/serializers/csv_options.py)、[RowsRepository](../DataManager/repositories.py)、[RowsDocument](../DataManager/documents.py) | a〜gの入力を読んで文書保存・再読。区切り、列名なし、列名置換、値だけのメタ、連結ヘッダ。`--pattern g`などで一つに絞れる |
| [csv_comments](../examples/csv_comments.py) | `python -m examples.csv_comments` | [CsvSerializer](../DataManager/serializers/csv.py)、[CsvOptions](../DataManager/serializers/csv_options.py)、[CsvKeyValueHeaderOptions](../DataManager/serializers/csv_options.py)、[CsvHeaderOptions](../DataManager/serializers/csv_options.py)、[CsvHeaderField](../DataManager/serializers/csv_options.py)、[SampleCommentCsvSerializer](../DataManager/serializers/sample_comment_csv.py)、[RowsRepository](../DataManager/repositories.py)、[RowsDocument](../DataManager/documents.py) | `examples/csv_data`のi〜i5（iii_1を含む）を読取り。自由コメントの読飛ばし/抽出、Made by行の専用解釈。引数・保存出力なし |
| [csv_k](../examples/csv_k.py) | `python -m examples.csv_k outputs/class-map/csv-k` | [CsvSerializer](../DataManager/serializers/csv.py)、[CsvOptions](../DataManager/serializers/csv_options.py)、[CsvHeaderOptions](../DataManager/serializers/csv_options.py)、[CsvHeaderField](../DataManager/serializers/csv_options.py)、[RowsRepository](../DataManager/repositories.py)、[RowsDocument](../DataManager/documents.py) | k.csvの連結Versionヘッダ、列名なし空白本文、型付きメタの復元と同形式への保存。保存先を省略すれば読取りだけ |
| [two_table_csv](../examples/two_table_csv.py) | `python -m examples.two_table_csv outputs/class-map/two-table-csv --pattern all` | [TwoTableCsvSerializer](../DataManager/serializers/two_table_csv.py)、[CsvOptions](../DataManager/serializers/csv_options.py)、[CsvHeaderOptions](../DataManager/serializers/csv_options.py)、[CsvHeaderField](../DataManager/serializers/csv_options.py)、[ObjectRepository](../DataManager/repositories.py)、[FileService](../DataManager/services.py)、[examples.two_table_csv.TablesDocument](../examples/two_table_csv.py) | AA/AAAの二段CSVを一つのモデルへ復元し、別型の上下段・メタ・末尾空セルを保存/再読。`--pattern AA`または`AAA`で選択 |
| [number_count_csv](../examples/number_count_csv.py) | `python -m examples.number_count_csv outputs/class-map/number-count-csv` | [NumberCountCsvSerializer](../DataManager/serializers/number_count_csv.py)、[RowsRepository](../DataManager/repositories.py)、[VersionedRowsRepository](../DataManager/versioning.py)、[VersionConverter](../DataManager/versioning.py)、[RowsDocument](../DataManager/documents.py)、[JsonlSerializer](../DataManager/serializers/jsonl.py)、[examples.number_count_csv.NumberModel](../examples/number_count_csv.py)、[examples.number_count_csv.CountModel](../examples/number_count_csv.py) | j.csvのNUMBER/COUNT二表→型付きV1 JSONL→V0 CSV。Flagなしと0の区別、編集後の件数更新、混在行の復元 |
| [versioned_csv](../examples/versioned_csv.py) | `python -m examples.versioned_csv outputs/class-map/versioned-csv` | [CsvSerializer](../DataManager/serializers/csv.py)、[CsvOptions](../DataManager/serializers/csv_options.py)、[CsvHeaderOptions](../DataManager/serializers/csv_options.py)、[CsvHeaderField](../DataManager/serializers/csv_options.py)、[RowsFunctionCodec](../DataManager/version_codecs.py)、[VersionedRowsRepository](../DataManager/versioning.py)、[VersionConverter](../DataManager/versioning.py)、[RowsDocument](../DataManager/documents.py) | 項目宣言型CSVの旧版読取、メタと本文の同時cast、現在JSONL保存、旧CSVへの別名保存。`RowsRepository`を入出力先に使う |

## KV・複数行ブロック・独自形式

| example | 実行コマンド | 主なクラス | 確認できる動作・条件 |
|---|---|---|---|
| [format_options](../examples/format_options.py) | `python -m examples.format_options outputs/class-map/format-options` | [JsonlSerializer](../DataManager/serializers/jsonl.py)、[KvOptions](../DataManager/serializers/kv.py)、[KvSerializer](../DataManager/serializers/kv.py)、[BlockRow](../DataManager/serializers/block_rows.py)、[BlockRowsOptions](../DataManager/serializers/block_rows.py)、[BlockRowsSerializer](../DataManager/serializers/block_rows.py)、[ObjectRepository](../DataManager/repositories.py)、[RowsRepository](../DataManager/repositories.py)、[FileService](../DataManager/services.py) | 混在JSONLの固定tagと追記、KVの値だけ/キー付きヘッダ、BlockRow.root/itemsと保存見出し |
| [text_headers](../examples/text_headers.py) | `python -m examples.text_headers outputs/class-map/text-headers` | [CsvSerializer](../DataManager/serializers/csv.py)、[CsvOptions](../DataManager/serializers/csv_options.py)、[CsvKeyValueHeaderOptions](../DataManager/serializers/csv_options.py)、[BlockRow](../DataManager/serializers/block_rows.py)、[BlockRowsOptions](../DataManager/serializers/block_rows.py)、[BlockRowsSerializer](../DataManager/serializers/block_rows.py)、[RowsRepository](../DataManager/repositories.py)、[RowsDocument](../DataManager/documents.py) | 空白本文、同一行の複数key:valueメタ、マーカーまでの追加ヘッダをCSV/ブロックで共通の文書APIへ接続 |
| [block_start_markers](../examples/block_start_markers.py) | `python -m examples.block_start_markers outputs/class-map/block-start-markers` | [BlockRow](../DataManager/serializers/block_rows.py)、[BlockRowsOptions](../DataManager/serializers/block_rows.py)、[BlockRowsSerializer](../DataManager/serializers/block_rows.py)、[RowsRepository](../DataManager/repositories.py)、[SerializationError](../DataManager/errors.py) | `record_boundary="start"`の開始マーカー、複数件、ヘッダだけの0件、列不足の拒否。`BlockRowsFormat`はSerializer内部で使われる |
| [extended_formats](../examples/extended_formats.py) | `python -m examples.extended_formats outputs/class-map/extended-formats --pandas` | [KvSerializer](../DataManager/serializers/kv.py)、[CsvSerializer](../DataManager/serializers/csv.py)、[BlockRowsSerializer](../DataManager/serializers/block_rows.py)、[CaptureSectionSerializer](../DataManager/serializers/sample_capture.py)、[CaptureCsvFileSerializer](../DataManager/serializers/sample_capture.py)、[PositionalCaptureSerializer](../DataManager/serializers/sample_capture.py)、[VersionedRowsRepository](../DataManager/versioning.py)、[RowsFunctionCodec](../DataManager/version_codecs.py)、[VersionConverter](../DataManager/versioning.py) | 架空の旧入力を標準形式へ接続。値ヘッダKV、CSVメタ、複数行、二表、位置依存入力と明示cast。`--pandas`でto_frame/from_frameも実行し、フラグ省略ならpandas不要 |

## 版変換・codec・YAML・維持項目

| example | 実行コマンド | 主なクラス | 確認できる動作・条件 |
|---|---|---|---|
| [versioned_codecs](../examples/versioned_codecs.py) | `python -m examples.versioned_codecs outputs/class-map/versioned-codecs` | [VersionedObjectRepository](../DataManager/versioning.py)、[VersionedRowsRepository](../DataManager/versioning.py)、[VersionConverter](../DataManager/versioning.py)、[ObjectModelCodec](../DataManager/object_models.py)、[RowsModelCodec](../DataManager/rows_models.py)、[FunctionCodec](../DataManager/version_codecs.py)、[RowsFunctionCodec](../DataManager/version_codecs.py)、[RowsDocument](../DataManager/documents.py) | Object/Rows共通のcodec構成、for_model、旧版キー、混在モデルtag、read_version、版キーなし入力、現在/旧版保存、設定ミスの拒否 |
| [versioned_object](../examples/versioned_object.py) | `python -m examples.versioned_object outputs/class-map/versioned-object` | [VersionedObjectRepository](../DataManager/versioning.py)、[VersionConverter](../DataManager/versioning.py)、[FunctionCodec](../DataManager/version_codecs.py)、[ObjectRepository](../DataManager/repositories.py)、[YamlSerializer](../DataManager/serializers/yaml.py)、[YamlDumpOptions](../DataManager/serializers/yaml.py)、[FileService](../DataManager/services.py)、[SettingsDocument](../DataManager/settings_versions.py) | Objectの版変換とcodecを明示構築。別置きYAMLテンプレート、V2入力→現在V4、維持項目、旧版出力、元ファイルの保持 |
| [versioned_rows](../examples/versioned_rows.py) | `python -m examples.versioned_rows outputs/class-map/versioned-rows` | [VersionedRowsRepository](../DataManager/versioning.py)、[VersionConverter](../DataManager/versioning.py)、[RowsRepository](../DataManager/repositories.py)、[CsvSerializer](../DataManager/serializers/csv.py)、[CsvKeyValueHeaderOptions](../DataManager/serializers/csv_options.py)、[JsonlSerializer](../DataManager/serializers/jsonl.py)、[RowsDocument](../DataManager/documents.py) | 旧CSVのmeta/本文を同時にupcastし、現在JSONLと旧CSVへ保存。単独の`rows_example`関数としても読める |
| [versioned_block_rows](../examples/versioned_block_rows.py) | `python -m examples.versioned_block_rows outputs/class-map/versioned-block-rows` | [VersionedRowsRepository](../DataManager/versioning.py)、[VersionConverter](../DataManager/versioning.py)、[RowsRepository](../DataManager/repositories.py)、[BlockRowsSerializer](../DataManager/serializers/block_rows.py)、[BlockRow](../DataManager/serializers/block_rows.py)、[BlockRowsOptions](../DataManager/serializers/block_rows.py)、[JsonlSerializer](../DataManager/serializers/jsonl.py)、[RowsDocument](../DataManager/documents.py) | V0 BlockRows⇔V1 JSONL、版別メタ名、単一/混在モデル、tagの自動登録、版キーなしV0出力 |
| [version_key_names](../examples/version_key_names.py) | `python -m examples.version_key_names outputs/class-map/version-key-names` | [VersionedRowsRepository](../DataManager/versioning.py)、[VersionConverter](../DataManager/versioning.py)、[RowsRepository](../DataManager/repositories.py)、[BlockRowsSerializer](../DataManager/serializers/block_rows.py)、[CsvHeaderOptions](../DataManager/serializers/csv_options.py)、[CsvHeaderField](../DataManager/serializers/csv_options.py)、[JsonlSerializer](../DataManager/serializers/jsonl.py) | V0の`config 0`とV1の`version`をメタモデルConfig.versionへ揃え、旧版のキー名に戻して出力する |
| [yaml_rows](../examples/yaml_rows.py) | `python -m examples.yaml_rows outputs/class-map/yaml-rows` | [RowsRepository](../DataManager/repositories.py)、[RowsDocument](../DataManager/documents.py)、[VersionedRowsRepository](../DataManager/versioning.py)、[VersionConverter](../DataManager/versioning.py)、[YamlRowsSerializer](../DataManager/serializers/yaml_rows.py) | ルートlistのYAML、メタ付き一覧、V2/V3だけのupcast/downcast。`YamlRowsSerializer`はRepositoryの標準構成から利用 |
| [versioned_files](../examples/versioned_files.py) | `python -m examples.versioned_files outputs/class-map/versioned-files` | [SettingsDocument](../DataManager/settings_versions.py)、[FileService](../DataManager/services.py)、[ObjectRepository](../DataManager/repositories.py)、[RowsRepository](../DataManager/repositories.py)、[BlockRowsSerializer](../DataManager/serializers/block_rows.py)、[BlockRow](../DataManager/serializers/block_rows.py)、[BlockRowsOptions](../DataManager/serializers/block_rows.py)、[VersionedObjectRepository](../DataManager/versioning.py)、[VersionedRowsRepository](../DataManager/versioning.py) | YAMLの版別テンプレートとmeta cast、属性8行の対応付けをまとめて確認。版付きObjectはcreate_settings_repository経由、Rowsはversioned_rows.rows_exampleを呼ぶ |
| [retained_values](../examples/retained_values.py) | `python -m examples.retained_values outputs/class-map/retained-values` | [ObjectRepository](../DataManager/repositories.py)、[YamlSerializer](../DataManager/serializers/yaml.py)、[YamlDumpOptions](../DataManager/serializers/yaml.py)、[examples.retained_values.SavedSettings](../examples/retained_values.py)、[VersionedObjectRepository](../DataManager/versioning.py)、[SettingsDocument](../DataManager/settings_versions.py) | 通常Objectのモデル内retained_values、YAML末尾への配置、V2→V4での維持/廃止項目、現在版とV2への再出力。版付き部分はcreate_settings_repository経由 |

## 配列・波形・Excel

| example | 実行コマンド | 主なクラス | 確認できる動作・条件 |
|---|---|---|---|
| [array_waveform](../examples/array_waveform.py) | `python -m examples.array_waveform outputs/class-map/array-waveform` | [BinaryRepository](../DataManager/binary_repository.py)、[NpzArraySerializer](../DataManager/serializers/arrays.py)、[ArrayDumpOptions](../DataManager/serializers/arrays.py)、[Hdf5WaveformSerializer](../DataManager/serializers/hdf5_waveform.py)、[Hdf5DumpOptions](../DataManager/serializers/hdf5_values.py)、[BinaryWaveformSerializer](../DataManager/waveform.py)、[WaveformRepository](../DataManager/waveform.py)、[WaveformOptions](../DataManager/waveform.py)、[VersionedWaveformRepository](../DataManager/versioning.py)、[WaveformModelCodec](../DataManager/waveform_models.py)、[WaveformDocument](../DataManager/waveform_models.py) | NPZ/HDF5の圧縮と配列往復、型付き波形V0⇔V1、旧版への暗黙丸め拒否、符号/バイト順/空配列、架空の復号・暗号化ハンドラ。h5py必須。V0とXORは架空例 |
| [excel_reports](../examples/excel_reports.py) | `python -m examples.excel_reports` | [ReportGenerator](../DataManager/Excel/api.py)、[ReportRecord](../DataManager/Excel/contracts.py)、[ReportItem](../DataManager/Excel/contracts.py)、[ReportSpec](../DataManager/Excel/models.py)、[SheetSpec](../DataManager/Excel/models.py)、[Column](../DataManager/Excel/models.py)、[Comparison](../DataManager/Excel/models.py) | サンプルのRecord/Itemを使い、コード指定とExcelテンプレート指定の2方式で帳票生成。出力は固定の`outputs/excel`の3つのxlsx。Excel依存が必要 |

## クラス名からの逆引き

表のexample名は上の対応表と同じです。詳しい実行コマンドは各行の同名exampleを参照してください。

| クラス | 主に見るexample | 見る箇所・補足 |
|---|---|---|
| [ObjectRepository](../DataManager/repositories.py) | formats / retained_values | 単一モデル・dictの保存と復元。通常保存と維持項目を比較 |
| [RowsRepository](../DataManager/repositories.py)、[RowsDocument](../DataManager/documents.py) | formats / metadata / repository_interfaces | 行一覧、混在行、メタ付き文書、save_document/load_document |
| [BinaryRepository](../DataManager/binary_repository.py)、[NpzArraySerializer](../DataManager/serializers/arrays.py)、[ArrayDumpOptions](../DataManager/serializers/arrays.py) | array_waveform | 配列のバイト列化、圧縮、ファイル保存 |
| [FileService](../DataManager/services.py)、[RowsFileService](../DataManager/services.py) | application_services / repository_interfaces | 保存先を固定する互換API |
| [FileReader](../DataManager/services.py)、[FileWriter](../DataManager/services.py) | application_services / workflow | FileService内部の読取/書込担当。workflowではFileWriterを直接使用 |
| [CsvSerializer](../DataManager/serializers/csv.py)、[CsvOptions](../DataManager/serializers/csv_options.py)、[CsvHeaderOptions](../DataManager/serializers/csv_options.py)、[CsvHeaderField](../DataManager/serializers/csv_options.py)、[CsvKeyValueHeaderOptions](../DataManager/serializers/csv_options.py) | csv_layouts / csv_comments / csv_k / metadata / text_headers | 本文の設定と項目宣言型/KV型ヘッダを見比べる |
| [SampleCommentCsvSerializer](../DataManager/serializers/sample_comment_csv.py) | csv_comments | sample_i5で自由文のMade byをメタへ抽出 |
| [TwoTableCsvSerializer](../DataManager/serializers/two_table_csv.py) | two_table_csv | 上下段が別型のAA/AAA |
| [NumberCountCsvSerializer](../DataManager/serializers/number_count_csv.py) | number_count_csv | NUMBER/COUNTの二表とFlag |
| [JsonSerializer](../DataManager/serializers/json.py)、[JsonDumpOptions](../DataManager/serializers/json.py) | formats / repository_interfaces | formatsはRepositoryの標準構成、repository_interfacesは不正値の検出。JsonDumpOptionsはJsonSerializer内部の既定値として使われ、独立した設定切替例はない |
| [JsonlSerializer](../DataManager/serializers/jsonl.py)、[JSONLDumpOptions](../DataManager/serializers/jsonl.py)、[JSONLLoadOptions](../DataManager/serializers/jsonl.py) | repository_interfaces / format_options / metadata | メタ、出力文字設定、外部入力の読取専用設定、混在tag |
| [YamlSerializer](../DataManager/serializers/yaml.py)、[YamlDumpOptions](../DataManager/serializers/yaml.py) | versioned_object / retained_values | YAMLの雛形と維持項目の配置 |
| [YamlRowsSerializer](../DataManager/serializers/yaml_rows.py)、[YamlRowsDumpOptions](../DataManager/serializers/yaml_rows.py) | yaml_rows / repository_interfaces | ルートlist/メタ付き一覧、字下げ設定 |
| [KvSerializer](../DataManager/serializers/kv.py)、[KvOptions](../DataManager/serializers/kv.py) | format_options / extended_formats | KVの本文と値だけ/キー付きヘッダ |
| [BlockRowsSerializer](../DataManager/serializers/block_rows.py)、[BlockRow](../DataManager/serializers/block_rows.py)、[BlockRowsOptions](../DataManager/serializers/block_rows.py) | format_options / block_start_markers / versioned_files | 直下/一覧の行定義、境界マーカー、属性8行 |
| [BlockRowsFormat](../DataManager/serializers/block_rows.py)、[BlockDocument](../DataManager/serializers/block_rows.py) | block_start_markers / versioned_block_rows | BlockRowsSerializer内部で文法の読取/書出しを担当。独立した直接呼出例ではない |
| [CaptureSectionSerializer](../DataManager/serializers/sample_capture.py)、[CaptureCsvFileSerializer](../DataManager/serializers/sample_capture.py)、[PositionalCaptureSerializer](../DataManager/serializers/sample_capture.py)、[CaptureCsvFormat](../DataManager/serializers/sample_capture.py) | extended_formats | 架空の複合CSV/位置依存形式。CaptureCsvFormatはSerializer内部で使用 |
| [ModelBinding](../DataManager/model_conversion.py) | repository_interfaces | sample_format_options/sample_validation_errorsで直接利用。モデルとの対応付けと検証エラー |
| [VersionConverter](../DataManager/versioning.py) | versioned_codecs / versioned_object / versioned_rows | 上位Repositoryから現在版/指定版への変換を実行 |
| [VersionedObjectRepository](../DataManager/versioning.py) | versioned_codecs / versioned_object / retained_values | Objectの旧版読取・現在版/指定版への保存 |
| [ObjectModelCodec](../DataManager/object_models.py) | versioned_codecs | sample_objectで標準モデルcodecを明示構築 |
| [FunctionCodec](../DataManager/version_codecs.py) | versioned_object / versioned_codecs | 独自の現在値へのdecode/encodeを接続。retained_valuesは設定用ファクトリー経由 |
| [VersionedRowsRepository](../DataManager/versioning.py) | versioned_codecs / versioned_rows / versioned_block_rows | Rowsの版別メタ・本文を扱うRepository |
| [RowsModelCodec](../DataManager/rows_models.py) | versioned_codecs | sample_rowsで混在行とメタの標準モデルcodecを明示構築 |
| [RowsFunctionCodec](../DataManager/version_codecs.py) | versioned_codecs / repository_interfaces / versioned_csv | 独自の現在文書をdecode/encodeするcodecを構築 |
| [SettingsDocument](../DataManager/settings_versions.py) | versioned_object / versioned_files / retained_values | 設定本体とretained_values、V2/V4への出し分け |
| [AnalysisLayout](../DataManager/analysis_layout.py)、[AnalysisFiles](../DataManager/analysis_files.py)、[AnalysisDocument](../DataManager/analysis_files.py) | analysis_layouts | 本体の保存構成とPresetsへの対応付け。AnalysisWorkspace内部からも利用 |
| [AnalysisWorkspace](../UseCase/analysis.py) | storage_locks / shared_editing / workflow | 初回保存、編集期間、対象別保存、互換出力 |
| [Storage](../DataManager/storage.py)、[EditSession](../DataManager/storage.py)、[EditorInfo](../DataManager/storage.py)、[LockInfo](../DataManager/file_io.py) | storage_locks / shared_editing | 共有管理場所、編集者、保存時の権利確認、OSガードの調査用情報 |
| [EditConflictError](../DataManager/storage.py)、[EditRevokedError](../DataManager/storage.py) | shared_editing | 通常編集の拒否と強制引継ぎ後の保存拒否 |
| [ExternalUpdater](../UseCase/external_updates.py)、[ExternalUpdateResult](../Domain/results.py) | workflow | 保存済み解析データから外部集約を更新し、反映結果を受け取る。失敗経路の専用実行スイッチはない |
| [ReportRepository](../DataManager/report_repository.py)、[ReportRow](../Domain/reporting.py) | workflow | 一つの明細からCSV/JSONL/任意のExcelへ出力 |
| [FrameReader](../DataManager/frames.py) | frame_reader | 列・dtypeを固定したDataFrame読取り。to_frame/from_frameはextended_formats --pandas |
| [WaveformRepository](../DataManager/waveform.py)、[WaveformOptions](../DataManager/waveform.py)、[WaveformHeader](../DataManager/waveform.py)、[WaveformDocument](../DataManager/waveform_models.py) | formats / array_waveform | 合成バイナリのload/peek、array_waveformではsaveとハンドラ接続も確認 |
| [BinaryWaveformSerializer](../DataManager/waveform.py) | array_waveform | 架空V0バイナリを共通文書へ直接読み書き |
| [VersionedWaveformRepository](../DataManager/versioning.py)、[WaveformModelCodec](../DataManager/waveform_models.py)、[WaveformDocument](../DataManager/waveform_models.py) | array_waveform | 型付きメタ、V0/V1キャスト、旧版出力と配列保護 |
| [Hdf5WaveformSerializer](../DataManager/serializers/hdf5_waveform.py)、[Hdf5DumpOptions](../DataManager/serializers/hdf5_values.py) | array_waveform | HDF5圧縮、空配列、バイト順。h5pyが必要 |
| [ReportGenerator](../DataManager/Excel/api.py)、[ReportRecord](../DataManager/Excel/contracts.py)、[ReportItem](../DataManager/Excel/contracts.py) | excel_reports | Record/Item派生モデルによるコード/テンプレート帳票 |
| [ReportSpec](../DataManager/Excel/models.py)、[SheetSpec](../DataManager/Excel/models.py)、[Column](../DataManager/Excel/models.py)、[Comparison](../DataManager/Excel/models.py) | excel_reports | シート・列・抽出条件の構成とコード方式の出力 |
| [WorkbookData](../DataManager/Excel/models.py)、[SheetData](../DataManager/Excel/models.py)、[RowData](../DataManager/Excel/models.py)、[HeaderData](../DataManager/Excel/models.py) | excel_reports | ReportGenerator.prepareと内部の投影処理を経由する出力モデル |
| [ConfigurationError](../DataManager/errors.py)、[SerializationError](../DataManager/errors.py) | repository_interfaces | 構成ミスやモデル検証失敗を、原因となる例外とともに確認 |
| [LockCleanupReport](../DataManager/file_io.py)、[LockCleanupIssue](../DataManager/file_io.py) | storage_locks | [7]〜[9]で開始/終了時の残存清掃、使用中・編集者情報の保護、削除/残存の結果。Storage.cleanup_guardsとcleanup_lock_filesは同じ結果型を返す |

## 同名クラスとサンプル定義の区別

| クラス | 定義 | 実行例・役割 |
|---|---|---|
| 本体のAnalysisFiles / AnalysisLayout / AnalysisDocument | [DataManager.analysis_files](../DataManager/analysis_files.py)、[DataManager.analysis_layout](../DataManager/analysis_layout.py) | analysis_layouts。本体は設定・測定の2ファイルをPresetsへ対応付ける |
| サンプル独自のAnalysisFiles / Layout / Presets | [examples.analysis_bundle.files](../examples/analysis_bundle/files.py)、[examples.analysis_bundle.models](../examples/analysis_bundle/models.py) | analysis_bundle。8ファイル構成を示す別実装で、本体AnalysisFilesの差替えではない |
| ProjectFiles | [examples.application_services](../examples/application_services.py) | application_services。用途別の窓口をまとめたサンプルの値オブジェクト |
| SavedSettings | [examples.retained_values](../examples/retained_values.py) | retained_values。通常ObjectRepositoryにretained_valuesを持たせるサンプルモデル |
| Settings / Measurement / ProcessingPresets / AnalysisPresets | [Domain.models](../Domain/models.py) | 本体入口、workflow、shared_editingなど。本体の業務モデル。各example内の同名Settings/Measurementは別モデル |
| ReviewSummary / AnalysisResult / DemoResult | [Domain.results](../Domain/results.py) | 本体入口で解析・再解析・表示へ渡す結果モデル。解析処理本体はDomain.analysis等の関数 |

## examples以外の本体入口

| コマンド | 主に確認するクラス・機能 |
|---|---|
| `python main.py outputs/class-map/main-csv` | AnalysisWorkspace、AnalysisFiles、ReportRepository、ProcessingPresets/AnalysisPresets、AnalysisResult/ReviewSummary/DemoResult。生データから加工・解析・再解析・CSV帳票まで |
| `python -m View.end_to_end outputs/class-map/main-jsonl --report-format jsonl` | 同じ本体の処理でJSONL帳票を選択 |
| `python main.py outputs/class-map/main-xlsx --report-format xlsx` | 同じ本体の処理でReportGeneratorを経由したExcel帳票。Excel依存が必要 |
| `python -m View.storage outputs/class-map/shared-root` | Storage.selectによる保存先の初回設定。配下の本体出力は同じ管理場所を使う |
| `python -m View.storage outputs/class-map/shared-root --cleanup` | Storage.cleanup_guards、LockCleanupReport、LockCleanupIssue。既存の保存領域の未使用ガードを清掃し、使用中・失敗・対象外は理由付きで残す |
| `python -m View.storage 既存保存先 --upgrade` | Storage.upgrade。全クライアント停止・更新後に旧規約を移行する保守操作。通常の学習実行には不要 |

## 現行exampleに専用の実行例がないAPI

| クラス・API | 現状と近い例 |
|---|---|
| [ObjectFileService](../DataManager/services.py)、[WaveformFileService](../DataManager/services.py) | 互換用の固定パス窓口。現行examplesからの直接利用なし。通常の流れはapplication_servicesのFileService、波形本体はformats/array_waveformを参照 |
| [ReportExportService](../DataManager/report_export.py) | 互換用のexport窓口。現行workflowはReportRepositoryを使用するため、このクラス自身の専用例ではない |
| [CustomTextSerializer](../DataManager/serializers/custom_text.py)、[CustomTextOptions](../DataManager/serializers/custom_text.py) | それぞれKvSerializer / KvOptionsの互換別名。旧名での直接利用例はなく、同じ実装の動作はformat_optionsで確認できる |
| AttributeBlockSerializer | [移行用ファクトリー関数](../DataManager/serializers/attribute_blocks.py)。クラスではない。現行の属性8行の例はversioned_filesでBlockRowsSerializerを直接使う |

`examples/analysis_bundle/files.py`と`models.py`はanalysis_bundleの補助モジュールで、個別の実行入口はありません。`__init__.py`も単独の実行例には数えていません。

対応は現行コードの呼出しと引数定義から確認しています。動作検証の実施範囲は[VALIDATION.md](../VALIDATION.md)、形式別の説明やサンプル出力の案内は[実行例一覧](../examples/README.md)を参照してください。


## HDF5の行一覧

| 実行例 | コマンド | 主に使うクラス | 確認する内容 |
|---|---|---|---|
| [hdf5_rows](../examples/hdf5_rows.py) | `python -m examples.hdf5_rows outputs/hdf5-rows` | [Hdf5RowsSerializer](../DataManager/serializers/hdf5_rows.py)、[Hdf5DumpOptions](../DataManager/serializers/hdf5_values.py)、[RowsRepository](../DataManager/repositories.py)、[VersionedRowsRepository](../DataManager/versioning.py) | dict・BaseModel・子モデル、None、attrsメタ、部分／分割読取・アトミック追記、CSV V0⇔HDF5 V1。h5py必須 |


## 画面間のSession引継ぎ

| 実行例 | コマンド | 主に使うクラス | 確認する内容 |
|---|---|---|---|
| [application_sessions](../examples/application_sessions.py) | `python -m examples.application_sessions` | [AppContext / LoginSession](../UseCase/application_context.py)、[AccountFiles](../DataManager/accounts.py)、[PreparationFiles](../DataManager/preparation/files.py)、[PreparationSession](../DataManager/preparation/session.py)、[PreparationEditor](../UseCase/preparation.py) | 設定だけを保持してFilesを都度生成。必須・補完可能・不在許容の読込、Presetsの独立性、差分保存、作業終了時の解放 |
