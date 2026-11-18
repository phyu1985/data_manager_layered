# Versioned Rows：メタと複数モデル

物理形式をRowsRepository、版間の意味の変更をVersionConverterへ任せ、for_modelsで現在モデルへ接続します。

```python
repository = VersionedRowsRepository.for_models(
    repository=raw_repository,
    converter=converter,
    metadata_model=CaptureMetadata,
    model_tags={Reading: "reading"},
    version_fields={0: "ver"},
)
document = repository.load_document("source.blocks")
repository.save_document("current.jsonl", document)
repository.for_version(0).save_document("export.blocks", document)
```

raw_repositoryは`RowsRepository(model=dict, ...)`とし、必要な拡張子へSerializerを登録します。モデルごとのRepositoryや、版ごとのBaseModelは不要です。

## メタも一緒にcastする

castの入力は内部の版番号・metadata・rowsを持つdictです。例えばV0のdeviceをV1のinstrumentへ改名し、V0出力では逆へ戻します。現在版のcastはフィールド名（by_alias=False）で揃えます。版付きのmetadata_by_alias=Trueは受け付けません。

version_fieldsで指定したキーはRepositoryが記録します。V0がverなら、BlockRowsのヘッダ宣言もverを使います。現在メタモデルは現在版のキー名へ合わせます。物理ヘッダとcast後のキーが不一致なら、余分な項目を捨てずエラーにします。

行だけ必要ならload、メタも保持するならload_documentを使います。saveでメタを省略すると現在メタモデルの既定値を使い、既存ファイルのメタは継承しません。必須メタがあれば明示するか文書を保存してください。

## 複数モデル

```python
model_tags: dict[type[Reading | Note], str] = {
    Reading: "reading",
    Note: "note",
}
```

この表をfor_modelsへ渡すと、現在の行型はReading | Note、JSONLのmodelsは登録した名前の一覧となります。raw側がdictでも、空一覧でもmodelsを記録します。元のRepository・Serializerは変更せず、構成をコピーします。

複数型では各行へtypeを追加し、単一型では追加しません。モデル自身の業務フィールドと衝突するならtag_fieldを変更します。旧版のkindや型情報の欠損をどう補うかはupcastへ書き、値の形から推測しません。

独自の組立てにはRowsFunctionCodecを使い、現在文書をRowsDocumentで受け渡します。構成の共通規則は[codec](VERSIONED_CODECS.md)を参照してください。

## 部分読み込みと更新

通常・版付きでload / save / load_document / save_document / iter_documents / append / update_documentの名前を揃えています。ただし版付きは文書全体のcast後に範囲を選択・分割するため、row_sliceやchunk_sizeで変換時のメモリは減りません。

append / update_documentは既存ファイルの版と設定した出力版の一致を要求します。旧版を暗黙に最新化しません。旧版を更新する場合もfor_versionで明示します。保存はファイル全体のアトミック置換です。

実行例：[単一・混在・版なしBlockRows](../examples/versioned_block_rows.py)、[CSVとJSONL](../examples/versioned_csv.py)、[二種類の表と末尾Flag](../examples/number_count_csv.py)。
