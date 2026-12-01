# CSVの本文とヘッダ設定

通常の表はCsvOptionsだけで扱う。メタがある場合だけ、項目が既知ならCsvHeaderOptions、項目名が不定ならCsvKeyValueHeaderOptionsを追加する。区切りや境界の推測はしない。

## 本文：CsvOptions

| 項目 | 既定値 | 用途 |
|---|---|---|
| delimiter | "," | セル区切り1文字。`;`・タブ・半角空白も可 |
| header | True | 列名行を読む・出力する。列名なしはFalse |
| columns | None | 入力見出しの全面置換と出力列順。header=Falseなら本文へ名前を付与 |
| column_prefix | "" | 列名行だけに付く`#`など。header=Trueで使用 |
| strip_column_names | False | 採用する入力列名の前後空白を除去 |
| field_separator | "." | 子dictのキーを平坦化する区切り |
| empty_as_none | True | 入力の空セルをNoneへ変換 |
| by_alias | False | モデル出力へserialization_aliasを使用 |
| allow_trailing_empty_columns | False | 期待列数を超える末尾空セルだけを入力で許容 |
| skipinitialspace | False | 入力セル先頭の引用符外の半角空白を読み飛ばす |
| allow_missing_last_column | False | セルがちょうど1個足りない行に末尾空セルを補う |
| read | CsvReadLayout() | 読み取る表の範囲を指定 |

delimiterが半角空白なら連続空白を区切りとして扱う。空セルは引用して表現する。その他のdelimiterで空白を読み飛ばす場合はskipinitialspaceを指定する。名前内部や引用符内の空白は保持する。

読取専用はstrip_column_names / empty_as_none / allow_trailing_empty_columns / skipinitialspace / allow_missing_last_column / read、出力専用はby_aliasである。`read_options / write_options`を指定すると共通options全体を置き換える。項目ごとのマージではない。

### 読み取る表の範囲：CsvReadLayout

| 項目 | 既定値 | 用途 |
|---|---|---|
| comment_prefixes | () | 先頭の説明コメントを読み飛ばす記号 |
| header_line | None | コメントと区別する列名行の先頭部分 |
| header_separator_char | None | 見出し直後の1行が指定文字の2文字以上の繰り返しなら読み飛ばす |
| body_end_marker | None | 指定の引用符なしセルが単独または行末にあれば、その行の手前で読取を終える |

`header_line`は半角空白のずれを許容した前方照合である。列名の後ろの付記は照合対象にせず、引用された列名の内容は保つ。コメントと列名の開始記号が重なるときは必須である。コメント行数を数える必要はない。

`n.csv` では `CsvReadLayout(header_separator_char="-", body_end_marker="**以上**")` を `read` に設定する。本文には `delimiter=" "` と `allow_missing_last_column=True` を指定する。先頭レコードの省略された `Comment` は既定の `empty_as_none=True` で `None` になる。

## 桁区切り付き整数

`18,296,325` のような値は、対象の `int` フィールドに `field_validator(mode="before")` を付けて変換できる。カンマ区切りCSVでは `"18,296,325"` と引用して1セルにする。空白区切りCSVでは `18,296,325` をそのまま1セルとして読める。[実行例](../examples/csv_grouped_int.py)は `python -m examples.csv_grouped_int` で確認できる。

## 項目が既知のメタ：CsvHeaderOptions

fieldsへ記載順に宣言する。宣言数が読取件数となり、本文との間に空行は不要である。

```python
serializer = CsvSerializer(
    options=CsvOptions(delimiter=";", column_prefix="#"),
    metadata=CsvHeaderOptions(
        fields=(
            CsvHeaderField.whitespace("version"),
            CsvHeaderField.separated("count"),
        ),
    ),
)
```

```text
version   0
count:  2
#id;name;value
1;taro;3
2;jiro;4
```

| CsvHeaderFieldの生成方法 | ファイル表現 |
|---|---|
| value_only("version") | `0`。キーを外から付与 |
| compact("version") | `version0` |
| whitespace("version") | `version   0` |
| separated("count") | `count: 2` |
| separated("count", "=") | `count=2` |
| compact("Version", prefix="#") | `#Version0`。メタのキーは`Version` |

| CsvHeaderOptionsの項目 | 既定値 | 用途 |
|---|---|---|
| fields | 必須 | 空でない、重複名のない項目一覧 |
| comment_prefixes | () | 最初のメタより前の説明だけを読み飛ばす |
| leading_comment_text | `""` | 保存時に最初のメタより前へ指定した説明文を出力する |
| allow_padding | False | メタ行末の余分な空CSVセルを許容 |
| empty_as_none | True | メタの空値をNoneへ変換 |

各項目は一つのCSVレコード内の値として扱う。値の引用・改行に対応する。先頭コメントを飛ばした後は宣言を読み切り、残りを本文へ渡す。キーのない日時などもvalue_onlyで同じ流れに収まる。

`d.csv` のような先頭説明を出力するには、`comment_prefixes=("#",)` と `leading_comment_text="#\n#   これはサンプル\n#"` を組み合わせる。説明文には空行と指定記号で始まる行を含められる。記号や空白は指定どおりに出力し、文末に改行がなければ補う。

## 項目名が不定のメタ：CsvKeyValueHeaderOptions

通常は`fixed_rows(n)`を使う。nは0以上で、CSV形式ならレコード数である。keyとvalueの2セルを読む。テキスト式は`.as_text(separator=":", multiple=False, prefix="")`を続けて指定し、この場合nは物理行数である。multiple=Trueなら一行の複数key-valueを扱う。

空行・マーカー終端だけは`until_blank_line()` / `until_marker("...")`で選ぶ。方式と無関係なオプションを並べて組み合わせない。`separator`や`empty_as_none`は各生成メソッドで指定できる。

## 列数と入れ子

- 見出しを採用しない場合はcolumnsで全列名を与える。g.csvの6列もこの方法である。
- 本文の非空dictはfield_separatorで平坦化する。list・空dict・任意オブジェクトはエラーである。必要なら用途別Serializerで明示的な変換を行う。
- 末尾delimiterはallow_trailing_empty_columnsで許容できる。非空の余剰セルは捨てない。

実行例：[a〜g](../examples/csv_layouts.py)、[i〜iii_1](../examples/csv_comments.py)、[k](../examples/csv_k.py)、[lとセル空白](../examples/csv_l.py)、[nと区切り線・終端](../examples/csv_n.py)。特殊なコメントの収集は[CSVコメント](CSV_COMMENTS.md)、二段表は[TwoTable](TWO_TABLE_CSV.md)を参照する。
