# Repository / Serviceの整合性と移行

FileServiceの例は互換用です。現在のアプリ構成は[保存構成・配列・Presets](ANALYSIS_STORAGE.md)を参照してください。

通常・版付きRowsの基本操作を揃えました。メタを保持する処理は、文書として読み書きします。

| 操作 | RowsRepository / VersionedRowsRepository |
|---|---|
| load(path, row_slice=...) | list[Row]を返す。省略時は全件 |
| save(path, rows) | Sequence[Row]を全件保存する |
| load_document(path, row_slice=...) | メタ全体と選択した行をRowsDocumentで返す |
| save_document(path, document) | メタと行を一緒に保存する |
| iter_documents(path, chunk_size=...) | メタ付きの行を指定件数ずつ返す |
| append(path, rows) | 既存メタを保ち、全件の一時ファイル置換で追記する |
| update_document(path, update) | 読込から変更・保存まで一つのロックで保護する |

VersionedRowsRepositoryの型引数は`[Metadata, Row]`です。版付きのload_documentは構成済みの現在メタ型を返し、明示したmetadata_modelへ変換することもできます。
`load`もメタを検証してから行を返します。旧版を推測で読み飛ばす処理はありません。

## メタを保持する呼び方

```python
repository = VersionedRowsRepository.for_models(
    repository=raw_repository, converter=converter,
    metadata_model=CaptureMetadata, model_tags={Reading: "reading"},
)
document = repository.load_document("source.blocks")
repository.save_document("current.jsonl", document)
repository.for_version(0).save_document("export.blocks", document)
```

通常のRowsRepositoryも構築時にmetadata_modelを指定でき、load_documentの戻り値を固定できます。
RowsDocumentRepositoryは廃止し、文書はRepositoryへ直接渡す形に統一しました。

RowsFileServiceも両Repositoryに対応します。load_document(metadata_model=CaptureMetadata)で型付きメタを取得し、省略時はdictで取得します。
互換用RowsFileService.appendは従来のappend_jsonl専用で、版付きには使えません。
新しいRepository.appendは通常・版付きの双方に対応し、版付きでは文書全体のcastも通します。
HDF5の範囲読取・分割読取・アトミック追記の性能上の違いは[HDF5の利用方法](HDF5_ROWS.md)を参照してください。

## 行だけの保存とメタの省略

VersionedRowsのsave(path, rows, metadata=metadata)でメタを渡せます。
for_modelsで構成した場合、省略時は現在メタモデルの既定値を使い、版番号は現在版に揃えます。
必須メタを補えない場合は保存前に失敗します。既存ファイルのメタを自動で引き継ぎません。
メタを残す必要がある場合はload_document / save_documentを使ってください。

独自の変換関数はRowsFunctionCodecへ接続し、現在文書をRowsDocumentで受け渡します。
メタ省略時の既定値やdictメタの正規化には、codecへmetadata_modelを指定します。
for_modelsはcodecも自動で構成します。独自codecをメタ検証のため空の行一覧で呼ぶことはありません。
Objectとの共通構成は[版付きRepositoryとcodec](VERSIONED_CODECS.md)を参照してください。

版付きのmetadata_by_alias=Trueは受け付けません。castの内部はフィールド名で統一し、旧版のメタ名はcastで変更します。
通常のRowsRepositoryでは引き続きmetadata_by_aliasを使えます。文書はRepositoryへ直接渡します。

## 型と例外

FileServiceは読取型と書込型を別々に推論します。listを読み、tupleを含むSequenceを保存できます。
手書きで型注釈を付ける場合は、`FileService[list[Reading], Sequence[Reading]]`と指定します。
型引数一つの場合は、従来どおり読取型と書込型を同じ型として扱います。

Object・Rowsとも、モデル検証の失敗はSerializationErrorで通知します。元のValidationErrorは例外の原因として残します。
ファイルが見つからない、ロック取得失敗などのI/O例外は従来どおりです。

現在モデル一つの版互換は`VersionedObjectRepository.for_model(repository=raw, converter=converter, model=Settings)`で構成できます。
維持項目を含む独自文書には、FunctionCodecへ既存のdecode_current / encode_currentを渡します。

## 形式専用設定

- JSONのindentは有効です。JSONLは1件1行のためindentを設けず、内部はNone固定です。
- JSONLのensure_asciiは形式メタ・利用者メタ・本文へ同じように適用します。
- JSONLLoadOptions(metadata="absent")は読取専用です。保存・追記はrequiredの構成を別に用意します。
- YAMLのRowsにはYamlRowsDumpOptionsでby_aliasと字下げを指定できます。テンプレート・コメント保持の設定はObject側に残します。
- CSVのheader_line、comment_prefixes、strip_column_names、allow_trailing_empty_columns、empty_as_noneは読取専用です。by_aliasは出力専用です。
- CsvSerializerのread_options / write_optionsは、共通optionsの全体を置き換えます。項目単位のマージはしません。

実行例は`python -m examples.repository_interfaces outputs/repository-interfaces`です。

## 今回の確認

- 既存回帰テスト313件が通過。ケース数は増やさず、関連する既存ケースの確認を補いました。
- 版変換・YAML・共通I/Fなど9種類の実行例と、5種類の型誤入力確認が通過しました。
- 変更したPythonファイルと追加例のPyrightはエラー・警告とも0件です。
- 全体のPyrightには、この検証環境でExcel / pandas関連の既存49件が残ります。変更前後で指摘位置は同一です。

波形のバイト列読取のメソッド名や旧互換名の公開など、前回の優先度「低」の項目は今回変更していません。
