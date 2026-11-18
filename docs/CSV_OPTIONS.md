# CSVの本文とヘッダ設定

通常の表はCsvOptionsだけで扱います。メタがある場合だけ、項目が既知ならCsvHeaderOptions、項目名が不定ならCsvKeyValueHeaderOptionsを追加します。区切りや境界の推測はしません。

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
| comment_prefixes | () | 先頭の説明コメントを読み飛ばす記号 |
| header_line | None | コメントと区別する列名行の先頭部分 |
| skipinitialspace | False | 入力セル先頭の引用符外の半角空白を読み飛ばす |

`header_line`は半角空白のずれを許容した前方照合です。列名の後ろの付記は照合対象にせず、引用された列名の内容は保ちます。コメントと列名の開始記号が重なるときは必須です。コメント行数を数える必要はありません。

delimiterが半角空白なら連続空白を区切りとして扱います。空セルは引用して表現してください。その他のdelimiterで空白を読み飛ばす場合はskipinitialspaceを指定します。名前内部や引用符内の空白は保持します。

読取専用はstrip_column_names / empty_as_none / allow_trailing_empty_columns / comment_prefixes / header_line / skipinitialspace、出力専用はby_aliasです。`read_options / write_options`を指定すると共通options全体を置き換えます。項目ごとのマージではありません。

## 項目が既知のメタ：CsvHeaderOptions

fieldsへ記載順に宣言します。宣言数が読取件数となり、本文との間に空行は不要です。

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
| allow_padding | False | メタ行末の余分な空CSVセルを許容 |
| empty_as_none | True | メタの空値をNoneへ変換 |

各項目は一つのCSVレコード内の値として扱います。値の引用・改行に対応し、元のコメントや空白数は再現しません。先頭コメントを飛ばした後は宣言を読み切り、残りを本文へ渡します。キーのない日時などもvalue_onlyで同じ流れに収まります。

## 項目名が不定のメタ：CsvKeyValueHeaderOptions

通常は`fixed_rows(n)`を使います。nは0以上で、CSV形式ならレコード数です。keyとvalueの2セルを読みます。テキスト式は`.as_text(separator=":", multiple=False, prefix="")`を続けて指定し、この場合nは物理行数です。multiple=Trueなら一行の複数key-valueを扱います。

空行・マーカー終端だけは`until_blank_line()` / `until_marker("...")`で選びます。方式と無関係なオプションを並べて組み合わせません。`separator`や`empty_as_none`は各生成メソッドで指定できます。

## 列数と入れ子

- 見出しを採用しない場合はcolumnsで全列名を与えます。g.csvの6列もこの方法です。
- 本文の非空dictはfield_separatorで平坦化します。list・空dict・任意オブジェクトはエラーです。必要なら用途別Serializerで明示的な変換を行います。
- 末尾delimiterはallow_trailing_empty_columnsで許容できます。非空の余剰セルは捨てません。

実行例：[a〜g](../examples/csv_layouts.py)、[i〜iii_1](../examples/csv_comments.py)、[k](../examples/csv_k.py)、[lとセル空白](../examples/csv_l.py)。特殊なコメントの収集は[CSVコメント](CSV_COMMENTS.md)、二段表は[TwoTable](TWO_TABLE_CSV.md)を参照してください。
