# DataFrameとPresets

一度だけ表にするならto_frame(rows, columns=...)、同じ列・dtypeで頻繁に読むならFrameReaderを使う。ModelBindingへpandas型を混ぜず、書式・版変換を終えてから表にする。

```python
reader = FrameReader(
    repository=RowsRepository(model=dict, base_directory=directory),
    columns=("name", "value"),
    dtypes={"value": "Float64"},
)
frame = reader.load("table.csv")
```

通常・版付きのRows読取を接続できる。FrameReaderは読取専用である。保存はfrom_frame(frame, model=...)で行へ戻し、メタが必要なら文書へ組み直す。列の取りこぼしを避け、欠損値はNoneへ揃える。追加依存はrequirements-pandas.txt、実行例は[frame_reader.py](../examples/frame_reader.py)である。

Presetsは加工・解析へ渡す入力、Sessionは編集中の状態、Filesは入出力の対応付けである。Presetsが20〜30項目になっても、数だけで細かい子モデルへ分ける必要はない。入力組立てと結果反映を一か所ずつにまとめ、処理ごとの要求を明示する。

同名項目の対応はfrom_attributes=Trueも使える。ただし可変値の共有を避けるため、必要なモデル・配列のコピー範囲を明示する。計算は入力を書き換えず、UseCaseが結果をSessionへ反映する。

構成例：[analysis_bundle/files.py](../examples/analysis_bundle/files.py)、[application_sessions.py](../examples/application_sessions.py)。全体像は[アプリのSession](APPLICATION_SESSIONS.md)を参照する。
