# Versioned Object / Rowsの共通構成

主な依存先を、両方とも`repository / converter / codec`へ揃えました。

| 部品 | 担当 |
|---|---|
| 元のRepository | パス・ロック・ファイルの読書き・Serializer選択 |
| VersionConverter | 登録された隣接版のupcast / downcast |
| codec | 現在のモデルと辞書の変換。Rowsではメタの検証・既定値も担当 |
| VersionedRepository | 上記を順に呼び、版の判別・管理キーの記録・保存版の選択を行う |

```mermaid
flowchart LR
    F[ファイル] --> R[元のRepository]
    R --> D[生の辞書]
    D --> U[版の判別 / upcast]
    U --> C[codec.decode]
    C --> M[現在の値]
    M --> E[codec.encode]
    E --> V[downcast / 保存版の記録]
    V --> W[元のRepositoryで保存]
```

モデルを生成する前にcastを完了させるため、過去のキーをPydanticで先に捨てません。
Objectは単一値、Rowsはメタと行の文書を変換します。Rowsの基本操作は引き続きload/saveが行一覧、load_document/save_documentが文書です。

## まず使う入口

```python
objects = VersionedObjectRepository.for_model(
    repository=raw_objects, converter=converter, model=Settings,
    version_fields={0: "config", 1: "version"},
)
rows = VersionedRowsRepository.for_models(
    repository=raw_rows, converter=converter,
    metadata_model=Metadata, model_tags={Reading: "reading"},
    version_fields={0: "config", 1: "version"},
)
```

for_model / for_modelsが現在モデルのcodecを組み立てます。モデルと版の対応を複数箇所へ手書きする必要はありません。
Rowsのメタ型はcodecへ一度だけ渡され、Repositoryはその型やPydantic設定を保持しません。

## codecを明示する場合

```python
object_codec = ObjectModelCodec(
    model=Settings, version_field=converter.version_field,
    current_version=converter.current_version,
)
objects = VersionedObjectRepository(
    repository=raw_objects, converter=converter, codec=object_codec,
    version_fields={0: "config"},
)

rows_codec = RowsModelCodec(
    metadata_model=Metadata, model_tags={Reading: "reading"},
    tag_field="type", version_field=converter.version_field,
    current_version=converter.current_version,
)
rows = VersionedRowsRepository(
    repository=raw_rows, converter=converter, codec=rows_codec,
    version_fields={0: "config"},
)
```

両codecの基本操作はdecode(dict) / encode(value)です。
Rowsでは行だけの保存にも対応するためdecode_metadata(dict)を追加で持ち、固定型名をmodel_namesで返します。
Repositoryはその固定名をJSONLへ自動で接続します。空一覧でもmodelsが欠けず、元のRepositoryやSerializerは変更しません。

codecを明示する場合、current_version / version_fieldはconverterと合わせます。
codec.encodeは現在版の版番号を含む辞書を返し、不一致は保存前に拒否します。標準の入口を使う場合、この構成は内部で行います。
現在版のRowsメタのキー名も特殊な場合は、for_modelsを使うとメタの管理項目も自動で揃います。

## 版の判別と記録

version_fields / read_version / target_version / for_versionは、両Repositoryで同じ意味です。
版情報の場所だけが、Objectでは辞書直下、Rowsではmetadata内になります。

- version_fieldsは、版ごとのファイル上のキー名。省略した版はconverter.version_fieldを使います。
- read_versionは、上記の場所の辞書を受け取りintを返す関数。標準の版キーで判断できない場合だけ使います。
- 欠損はV0。標準判別では整数と十進整数の文字列を扱い、bool・未来版・矛盾した版キーは拒否します。
- Noneはその版のファイルへ版キーを書かない指定。V1以降で使う場合はread_versionが必要です。
- 対応表のキー名は版管理用として予約されます。通常の業務項目の名前として再利用しません。
- 通常項目の改名・補完・廃止はcastへ残します。値から版や復元モデルを勝手に推測しません。

Objectでcodecへ渡す内部の版キーはconverter.version_fieldに統一します。
Rowsは文書直下の内部版とmetadataの保存版を分け、現在版のメタ名はmetadata_modelの項目名と合わせます。
保存版を切り替えても読込結果は現在モデルです。for_versionはcodecと読取規則を保ち、元の構成を変更しません。

## 既存の独自変換関数を使う場合

```python
objects = VersionedObjectRepository(
    repository=raw_objects, converter=converter,
    codec=FunctionCodec(decode_current=decode_settings, encode_current=encode_settings),
)
rows = VersionedRowsRepository(
    repository=raw_rows, converter=converter,
    codec=RowsFunctionCodec(
        decode_current=decode_document, encode_current=encode_document,
        metadata_model=Metadata, model_names=("reading",),
    ),
)
```

RowsFunctionCodecは、メタだけの復元に文書全体のdecodeを使いません。
メタの件数と本文が関連する関数も、空の行一覧で勝手に呼ばれることなく使えます。
metadata_modelを省略する構成では、メタも含めた既存関数の振る舞いを保ちます。
その場合、行だけの保存ではmetadataを明示し、メタのdict入力をモデルへ直す場合はcodecへmetadata_modelを指定します。

直接の独自codecも構成できます。ObjectはVersionCodec、RowsはRowsCodecのProtocolを満たせばよく、基底クラスの継承は不要です。

## 互換と残した違い

旧コンストラクターのdecode_current / encode_currentと、Rowsのmetadata_model指定は互換用に残しています。
metadata_version_fieldsもversion_fieldsの旧名として受け付けますが、二つの同時指定はエラーです。
codecと旧decode_current / encode_current / metadata_modelの同時指定もエラーです。
既存のcast関数とRowsDocumentは維持しています。文書はRepositoryのload_document / save_documentへ直接渡します。

YAMLテンプレートはObjectだけが扱います。Rowsへ使わないテンプレート設定を追加していません。
Rowsのメタ出力名の版変更はcastへ記述し、metadata_by_alias=Trueは引き続き拒否します。

実行例は`python -m examples.versioned_codecs outputs/versioned-codecs`です。
sample_object、sample_rows、sample_custom_readersを分けてあり、直接codecを指定する構成と便利な入口の両方を確認できます。


波形のMeta＋配列も同じ接続方法で扱えます。[版付き波形](WAVEFORM_VERSIONS.md)を参照してください。

## 検証

既存回帰テスト313件、版付き・テンプレート・混在モデルなどの実行例12種類、型誤入力確認5種類が通過しました。
変更したPythonコードはPyrightのエラー・警告とも0件です。
全体にはこの検証環境でExcel / pandas関連の既存49件が残りますが、変更前後で指摘位置は同一です。
出力見本は[sample_outputs/versioned_codecs](../sample_outputs/versioned_codecs)です。
