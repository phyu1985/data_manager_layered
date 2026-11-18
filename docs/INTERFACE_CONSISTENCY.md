# I/Fと互換名

基本操作は通常・版付きで揃えます。Objectのloadは一つの値、Rowsのloadは行一覧、メタを含むRowsはload_documentです。版変換の有無だけで返却値の種類を変えません。

| Rowsの操作 | 契約 |
|---|---|
| load / save | listの読込 / Sequenceの全件保存 |
| load_document / save_document | メタと行の読書き |
| iter_documents | メタを含む文書をchunk_size件ずつ返す |
| append | 既存メタを保ち、全件をアトミック置換 |
| update_document | 一つのロック内で読込・コールバック・保存 |

版付きのappend / update_documentは出力設定と元ファイルの版の一致を要求します。範囲読取の性能差は[HDF5](HDF5_ROWS.md)、型引数の順序は[メタ](METADATA.md)を参照してください。

モデル検証の失敗はSerializationErrorとし、元のValidationErrorを原因に保持します。ファイル不在・ロック失敗などはI/O例外として扱い、新規既定値へ読み替えません。

## 旧名の扱い

| 旧名・旧入口 | 現在の扱い |
|---|---|
| RowsDocumentRepository / RowsDocumentSerializer | 廃止。RowsRepository / RowsSerializerへ文書操作を統合 |
| BinaryWaveformDocumentSerializer / WaveformObject | 廃止。BinaryWaveformSerializer / WaveformDocumentへ統合 |
| NpzWaveformSerializer | 廃止。波形V1はHDF5。一般配列用NpzArraySerializerは別用途で維持 |
| AttributeBlockSerializer | BlockRowsSerializerを構成する互換入口 |
| PositionalCaptureReader | 削除済み。独自位置指定テキストはPositionalCaptureSerializer |
| ObjectFileService / RowsFileServiceなど | 既存コード用。新規処理はRepository / Files |
| VersionedRepositoryのdecode_current / encode_current指定 | 互換入口。新規構成はcodecまたはfor_model / for_models |

短い委譲でも、既存利用や型契約のために残すものがあります。共通基底クラスを作ってすべての操作を一律に公開する構成にはしません。

実行例：[repository_interfaces.py](../examples/repository_interfaces.py)。現在の検証結果は[VALIDATION](../VALIDATION.md)へ集約しています。
