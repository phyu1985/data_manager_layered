# 行一覧とメタ情報

本文だけなら`load / save`、ファイルのメタも保持するなら`load_document / save_document`を使います。行だけのsaveは既存メタを引き継ぎません。

```python
repository = RowsRepository(
    model=Reading,
    metadata_model=CaptureMetadata,
    base_directory=directory,
)
document = repository.load_document("source.jsonl")
repository.save_document("copy.jsonl", document)
```

`document`は`RowsDocument[CaptureMetadata, Reading]`です。メタは構築時に固定するか、`load_document(..., metadata_model=...)`で読み込みごとに指定できます。省略時はdictです。

| 型 | 型引数の順序 |
|---|---|
| RowsDocument | Metadata, Row |
| RowsRepository | Row, Metadata（省略時dict） |
| VersionedRowsRepository | Metadata, Row |

型引数の順序には上記の違いがあります。通常はmodel / metadata_modelまたはfor_modelsから推論させます。

## 二種類のメタを混ぜない

| JSONL内の場所 | 担当 | 内容 |
|---|---|---|
| `__meta__` | JsonlSerializer | schema_version、modelsなど形式・型照合情報 |
| `metadata` | アプリケーション | ファイルの版、装置、日時など |
| 各データ行 | アプリケーション | レコード本体 |

`models`は構成した型名の一覧で、実際に出現した型の集計ではありません。版番号のcastは利用者メタへ行い、JSONLのschema_versionとは分けます。

CSVは設定した先頭ヘッダ、BlockRowsは宣言したヘッダ、YAMLはmetadata、HDF5はmetadataグループへ対応します。同じRowsDocumentを受け渡しても、各形式の表現可能な値・キーの制約は残ります。

## 版変換と更新

- 版付きRowsはメタと本文を一文書としてcastし、現在のモデルへ復元します。
- `save(path, rows, metadata=...)`も使えます。メタ省略時は現在メタモデルの既定値を使用し、必須値が足りなければ失敗します。
- 既存メタを保持した追記は`append`、変更は`update_document`へ渡します。どちらも既存文書を読み、ファイル全体をアトミックに置換します。

実行例：[metadata.py](../examples/metadata.py)、[versioned_rows.py](../examples/versioned_rows.py)。JSONL設定は[形式別設定](FORMAT_OPTIONS.md)、版付き構成は[Versioned Rows](VERSIONED_ROWS.md)を参照してください。
