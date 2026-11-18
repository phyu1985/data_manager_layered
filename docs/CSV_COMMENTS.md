# CSVのコメントと列名の識別

よくある「先頭の説明コメント＋#付き列名」はCsvSerializer、説明文から特定の値を収集する形式は用途別Serializerで扱います。コメント内の任意の文章を読む規則はCsvOptionsへ増やしません。

| 入力例 | 読み方 |
|---|---|
| i.csv | delimiterを半角空白にする |
| ii.csv | 既知のメタをCsvHeaderFieldのprefix付きで宣言 |
| iii.csv / iii_1.csv | comment_prefixes、column_prefix、header_lineで列名を識別 |
| iiii.csv / i5.csv | SampleCommentCsvSerializerで必要なコメントを抽出後、本文をCsvSerializerへ委譲 |

## 行数を指定せず列名へ進む

`CsvOptions(comment_prefixes=("#",), column_prefix="#", header_line="#index name value", delimiter=" ")`のように、列名の先頭を宣言します。先頭説明と空行を飛ばし、header_lineへ合う行を列名として読みます。末尾の付記と半角空白のずれは許容します。

列名をそのまま採用しないならcolumnsも指定します。コメント記号だけを指定して列名まで捨てる設定は、構成時に拒否します。

## コメントから値を収集する

[sample_comment_csv.py](../DataManager/serializers/sample_comment_csv.py)のSampleCommentCsvSerializerは、iiii / i5向けの実例です。i5の`taro yamada`をuser、`2026/11/10`をupdated_atとしてメタへ入れます。本文の分割・列変換はCsvSerializerへ任せます。

このクラスは全コメント文法を吸収する汎用品ではありません。別形式なら専用の抽出規則を追加・作成し、共通のCSV処理へ渡します。説明コメントの原文・位置の保存は対象外です。

入力と実行方法：[csv_data](../examples/csv_data)、[csv_comments.py](../examples/csv_comments.py)。本文設定の全項目は[CSV設定](CSV_OPTIONS.md)を参照してください。
