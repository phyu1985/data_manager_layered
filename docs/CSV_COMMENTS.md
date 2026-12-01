# CSVのコメントと列名の識別

よくある「先頭の説明コメント＋#付き列名」はCsvSerializer、説明文から特定の値を収集する形式は用途別Serializerで扱う。コメント内の任意の文章を読む規則はCsvOptionsへ増やさない。

| 入力例 | 読み方 |
|---|---|
| i.csv | delimiterを半角空白にする |
| ii.csv | 固定行メタをCsvKeyValueHeaderOptions.fixed_rows(1).as_text(prefix="# ")で読む |
| iii.csv / iii_1.csv | comment_prefixes、column_prefix、header_lineで列名を識別 |
| iiii.csv / i5.csv | SampleCommentCsvSerializerで必要なコメントを抽出後、本文をCsvSerializerへ委譲 |

## 行数を指定せず列名へ進む

`CsvOptions(column_prefix="#", delimiter=" ", read=CsvReadLayout(comment_prefixes=("#",), header_line="#index name value"))`のように、列名の先頭を宣言する。先頭説明と空行を飛ばし、header_lineへ合う行を列名として読む。末尾の付記と半角空白のずれは許容する。

列名をそのまま採用しないならcolumnsも指定する。コメント記号だけを指定して列名まで捨てる設定は、構成時に拒否する。

## コメントから値を収集する

[sample_comment_csv.py](../DataManager/serializers/sample_comment_csv.py)のSampleCommentCsvSerializerは、iiii / i5向けの実例である。i5の`taro yamada`をuser、`2026/11/10`をupdated_atとしてメタへ入れる。本文の分割・列変換はCsvSerializerへ任せる。

このクラスは全コメント文法を吸収する汎用品ではない。別形式なら専用の抽出規則を追加・作成し、共通のCSV処理へ渡す。説明コメントの原文・位置の保存は対象外である。

入力と実行方法：[csv_data](../examples/csv_data)、[csv_comments.py](../examples/csv_comments.py)。本文設定の全項目は[CSV設定](CSV_OPTIONS.md)を参照する。
