# 行一覧とメタ情報

本文だけなら`load / save`、ファイルのメタも保持するなら`load_document / save_document`を使う。行だけのsaveは既存メタを引き継がない。

```python
repository = RowsRepository(
    model=Reading,
    metadata_model=CaptureMetadata,
    base_directory=directory,
)
document = repository.load_document("source.jsonl")
repository.save_document("copy.jsonl", document)
```

`document`は`RowsDocument[CaptureMetadata, Reading]`である。メタは構築時に固定するか、`load_document(..., metadata_model=...)`で読み込みごとに指定できる。省略時はdictである。

| 型 | 型引数の順序 |
|---|---|
| RowsDocument | Metadata, Row |
| RowsRepository | Row, Metadata（省略時dict） |
| VersionedRowsRepository | Metadata, Row |

型引数の順序には上記の違いがある。通常はmodel / metadata_modelまたはfor_modelsから推論させる。

## 二種類のメタを混ぜない

| JSONL内の場所 | 担当 | 内容 |
|---|---|---|
| `__meta__` | JsonlSerializer | schema_version、modelsなど形式・型照合情報 |
| `metadata` | アプリケーション | ファイルの版、装置、日時など |
| 各データ行 | アプリケーション | レコード本体 |

`models`は構成した型名の一覧で、実際に出現した型の集計ではない。版番号のcastは利用者メタへ行い、JSONLのschema_versionとは分ける。

CSVは設定した先頭ヘッダ、BlockRowsは宣言したヘッダ、YAMLはmetadata、HDF5はmetadataグループへ対応する。同じRowsDocumentを受け渡しても、各形式の表現可能な値・キーの制約は残る。

## 版変換と更新

- 版付きRowsはメタと本文を一文書としてcastし、現在のモデルへ復元する。
- `save(path, rows, metadata=...)`も使える。メタ省略時は現在メタモデルの既定値を使用し、必須値が足りなければ失敗する。
- 既存メタを保持した追記は`append`、変更は`update_document`へ渡す。どちらも既存文書を読み、ファイル全体をアトミックに置換する。

実行例：[metadata.py](../examples/metadata.py)、[versioned_rows.py](../examples/versioned_rows.py)。JSONL設定は[形式別設定](FORMAT_OPTIONS.md)、版付き構成は[Versioned Rows](VERSIONED_ROWS.md)を参照する。
