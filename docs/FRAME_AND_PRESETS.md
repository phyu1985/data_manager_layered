# DataFrameの読取とPresetsの対応付け

一度だけ表にするなら、従来どおりto_frame(rows, columns=...)で十分です。
同じ列・dtypeで頻繁に読む場合はFrameReaderへまとめます。

```python
reader = FrameReader(
    repository=RowsRepository(model=dict, base_directory=directory),
    columns=("name", "value"), dtypes={"value": "Float64"},
)
frame = reader.load("table.csv")
```

FrameReaderはパスを固定せず、RepositoryのloadとDataFrame変換を組み合わせます。
RowsRepositoryでもVersionedRowsRepositoryでも、行一覧の読取契約を満たすものを接続できます。
ModelBindingへpandas型を混ぜず、CSVの独自ヘッダや版変換を終えてから表にします。

読取専用です。メタを持たないDataFrameをそのまま保存してファイルのメタを消す処理は提供しません。
保存時はfrom_frame(frame, model=...)で行へ戻し、必要なメタを含めてRepositoryへ渡してください。
pandasは追加依存で、利用する場合はrequirements-pandas.txtを導入します。

実行例: `python -m examples.frame_reader outputs/frame-reader`。

Presetsの20〜30項目は、数だけで細かい子モデルへ分ける必要はありません。
[解析一式の保存構成](ANALYSIS_STORAGE.md)とexamples/analysis_bundle/files.pyのassemble_presetsを参照してください。
読込の対応付けを一か所、保存側を対象モデルごとにまとめ、同名項目にはfrom_attributes=Trueを使います。
