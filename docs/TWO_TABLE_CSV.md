# 二段のCSV：AA / AAA

TwoTableCsvSerializerは、一つのファイル内に二つのCSVが続く形式のための部品である。モデル専用ではないが、あらゆる複合テキストを読む汎用品でもない。上段・下段へそれぞれCsvSerializerを渡す。

| 範囲 | 構成 |
|---|---|
| 上段 | メタ、列名、本文 |
| 境界 | 最初の空CSVレコード |
| 下段 | メタ、列名またはマーカー、本文 |

引用符内の改行・空行は境界ではない。上段・下段の読取後にメタを統合し、本文はupper / lowerとして持つ。上段・下段のメタキーは重複させない。

既定の件数キーはupper_count_field="count"、lower_count_field="number"である。件数と実際の本文を照合し、保存時も件数を勝手に書き換えない。AAAの余分な末尾空セルは、該当するCsvOptionsのallow_trailing_empty_columnsで扱う。

このSerializerはObject型の文書を扱う。二種類のモデルを一つのrowsへ混在させる版付きの接続には[Number / Countの例](NUMBER_COUNT_CSV.md)を参照する。部分更新やテンプレート合成は扱わない。

実装：[two_table_csv.py](../DataManager/serializers/two_table_csv.py)。実行例：[two_table_csv.py](../examples/two_table_csv.py)。

```console
python -m examples.two_table_csv outputs/two-table-csv --pattern all
```
