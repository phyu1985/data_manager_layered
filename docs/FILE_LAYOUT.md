# ファイル配置と旧構成の対応

| 旧ファイル・場所 | 現在の場所・役割 |
|---|---|
| data_manager_redesign/src/data_manager/ | DataManager/の汎用Repository・Serializer |
| examples/analysis_models.py | Domain/models.py |
| examples/analysis_workflow.py | UseCase/analysis.py、Domain/processing.py |
| examples/analysis_files.py | DataManager/analysis_files.py |
| examples/settings_versions.py | DataManager/settings_versions.py |
| examples/end_to_end.py | View/end_to_end.py、UseCase/end_to_end.py、Domainの各処理 |
| examples/report_export.py | Domain/reporting.py、DataManager/report_repository.py |
| examples/external_updates.py | UseCase/external_updates.py、DataManager/summary.py |
| excel_reports/reporting/ | DataManager/Excel/ |
| excel_reports/example.py | examples/excel_reports.py（現importへ変更） |
| example.py（各形式） | examples/formats.py |
| examples/application_services.py | examples/application_services.py |
| examples/run_analysis_workflow.py | examples/workflow.py |

DataManager内の一般的なファイルは、repositories.py（ファイル操作）、file_io.py（ロック・原子的置換）、model_conversion.py（モデルと辞書）、versioning.py（隣接版キャスト）、services.py（旧FileServiceの互換窓口）、waveform.py（V0波形の読書き）です。

serializers/にはjson.py・yaml.py・yaml_rows.py・custom_text.py・csv.py・jsonl.pyがあり、field_paths.pyがCSVの入れ子項目の列対応、yaml_values.pyがObject/Rowsで共用するYAML解析・値検証を担当します。DataManager/Excelにはapi.py・contracts.py・models.py・project.py・excel.py・template.pyと業務明細を橋渡しするadapter.pyがあります。

sample_dataは入力例、outputsは実行時出力（Git対象外）、testsは回帰テスト、typecheckは型検査用です。reference/previous_projectsには元の3フォルダのコード・説明・テンプレート・残っていた合成出力例を保存しています。仮想環境・Git履歴・キャッシュ・ロックは含めません。reference/development_notesには開発途中の図・説明も段階別に残しています。

現在の正しいimportはルートから`from DataManager ...`等です。reference内には古いsrcやexamplesを使った説明・コードがあり、現在の入口として使わないでください。元のディスク上のフォルダは変更しません。

## メタ付き一覧の追加

DataManager/documents.pyが共通のRowsDocument、serializers/csv_options.pyの設定型が本文とヘッダを分け、csv_headers.pyがCSVの境界規則を担当します。RepositoryとRowsFileServiceのload_document / save_documentはCSV・JSONL・YAML共通です。例はexamples/metadata.py、詳細は[METADATA.md](METADATA.md)です。

## 共有編集権と拡張形式

DataManager/storage.pyは保存領域の識別・編集権・保存確定時のガード、serializers/kv.pyは標準KVと既存コメントヘッダ、block_rows.pyは複数行レコードを担当します。sample_capture.pyは架空の2表CSV・位置依存入力の専用処理です。frames.pyはオプションのpandas変換です。詳細は[拡張形式](EXTENSION_GUIDE.md)と[共有編集権](SHARED_EDITING.md)を参照してください。

## 窓口の役割整理

DataManager/services.pyは旧FileService / FileReader / FileWriterの互換用です。新しい経路はRepositoryを直接使い、AnalysisFilesが配置と対象別保存をまとめます。repositories.pyがObjectRepository / RowsRepository、versioning.pyがVersionedObjectRepository / VersionedRowsRepository / VersionedWaveformRepositoryです。UseCase/analysis.pyはAnalysisWorkspace、processing.pyは加工入力の組立て、external_updates.pyはExternalUpdaterです。帳票はDataManager/report_repository.pyのReportRepositoryへ移し、report_export.pyは旧名の互換窓口です。詳細は[FILE_INTERFACES.md](FILE_INTERFACES.md)を参照してください。

attribute_blocks.pyは旧AttributeBlockSerializerの移行窓口、block_rows.pyはBlockRowによる直下・一覧への対応付け、examples/versioned_files.pyはYAMLの版別テンプレート・metaの版変換・属性行の例です。構成と保存順は[TEMPLATES_AND_VERSIONS.md](TEMPLATES_AND_VERSIONS.md)を参照してください。

## 配列・波形・配置の追加

- `DataManager/binary_repository.py`：バイト列のSerializerとファイルのロック・保存を接続。
- `DataManager/serializers/arrays.py`：配列のNPZ保存、圧縮／非圧縮の切替。
- `DataManager/waveform_models.py`：現在のMetaと配列を持つWaveformDocumentとcodec。
- `DataManager/waveform.py`：V0を共通の辞書へ直接読み書きするBinaryWaveformSerializerと、WaveformDocumentを返すWaveformRepository。
- `DataManager/serializers/hdf5_waveform.py`：V1以降のHDF5波形、配列の直接読書き。
- `DataManager/analysis_layout.py`：本体の配置設定と旧フォルダの読取専用・新規作成の入口。
- `examples/analysis_bundle/`：架空の8種類のファイルを扱う構成例。本体の実在モデルを増やすものではない。

使い分けは[解析ファイルの構成](ANALYSIS_STORAGE.md)、[波形の版変換](WAVEFORM_VERSIONS.md)、[DataFrameとPresets](FRAME_AND_PRESETS.md)を参照してください。

- `DataManager/serializers/hdf5_rows.py`：同じキーの行を列datasetへ保存するHdf5RowsSerializer。入れ子の列をJSONで復元し、直接／部分／分割読取にも対応。
- `DataManager/serializers/hdf5_values.py`：波形と行一覧で共有する圧縮設定、attrs主体のメタ表現。


## Sessionを引き継ぐ模擬画面

- `Domain/accounts.py`：利用者の識別情報。
- `DataManager/application_settings.py` / `accounts.py`：起動設定と利用者一覧の読取。
- `DataManager/preparation/session.py` / `files.py`：前準備の編集データとフォルダ単位の読込・比較・保存。
- `UseCase/application_context.py` / `login.py` / `preparation.py`：共有する状態、利用者選択、編集権とPresetsの組立て・反映。
- `View/session_flow.py`：同期の画面遷移を模擬する入口。
- `examples/application_sessions.py`：架空の入力を用意し、上記を動かす実行例。

全体の関係と保存規則は[AppContext・Session・Files](APPLICATION_SESSIONS.md)を参照してください。
