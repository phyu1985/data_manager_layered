# JSONL・KV・BlockRowsの設定

設定はSerializerの生成時に確定し、Repositoryは既定値を複製しません。CSVは[専用ページ](CSV_OPTIONS.md)、YAML一覧は[YAML Rows](YAML_ROWS.md)を参照してください。

## JSONL

| 設定 | 項目と既定値 |
|---|---|
| JSONLDumpOptions | by_alias=False、ensure_ascii=False |
| JSONLLoadOptions | metadata="required" |

1件1行のためindentはありません。ensure_asciiは本文・利用者メタ・形式メタへ共通に適用します。

`JsonlSerializer.for_models(model_tags=...)`でモデル名を登録し、辞書だけならfor_dictを使います。混在モデルはtypeキーで復元し、業務モデルへ判別子を定義する必要はありません。登録名とモデルを値の形から推測しません。

通常出力は先頭に`__meta__`を持ちます。saveは行一覧のschema_version=1、save_documentはmetadata付きのschema_version=2を出力します。利用者メタが空でも後者の形を保ちます。

`JSONLLoadOptions(metadata="absent")`は外部のメタなしJSONLを読む専用設定です。その構成で保存・直接追記・mixedは行えません。保存にはrequiredの構成を使います。

## KVテキスト

| KvOptionsの項目 | 既定値 | 用途 |
|---|---|---|
| by_alias | False | 出力名 |
| separator | "." | 子のキーの階層 |
| key_value_separator | ":" | 本文のキーと値 |
| comment_prefixes | ("#", ";") | コメントの開始記号 |
| inline_comments | True | 引用符外の行末コメント |

コメントヘッダもモデルへ入れる場合は`options.with_value_header(("saved_at", "version"))`で値へキーを与えるか、`with_key_value_header()`でコメント自身のキーを使います。両方ともskipで先頭の不要なヘッダ行を指定でき、元の設定を変えない新しい設定を返します。

ヘッダ取り込みは読み込み側の規則です。出力は識別行のない通常のkey/valueへ揃え、値をJSONとして表します。旧コメントの位置や`#v0 / #v1`の文法識別行は保存・要求しません。

## BlockRows

| BlockRowsOptionsの項目 | 既定値 | 用途 |
|---|---|---|
| delimiter | ";" | 行内のセル区切り |
| marker | "#" | 独立したレコード境界行 |
| header_prefix | "#" | 列名定義行の開始記号 |
| rows | None | 行とモデルの対応。Noneでの推定は読取専用 |
| empty_as_none | True | 空値をNoneへ |
| by_alias | False | 出力名 |
| metadata | None | ヘッダのメタ宣言 |
| record_boundary | "end" | 境界をレコード末尾または先頭として扱う |

`BlockRow.root(*columns, header=...)`でルート項目、`BlockRow.items(target, *columns, header=...)`で子の属性一覧を宣言します。同じstart / lengthが別の属性行に現れても、所属先で区別できます。ルート内の同じ保存先への重複は拒否します。

endはレコード末尾のマーカーを要求します。startは各レコードの前に独立行の#を置き、最終レコードはEOFで終了します。レコード0件に閉じる#は不要です。保存にはrows宣言が必要です。

実行例：[format_options](../examples/format_options.py)、[text_headers](../examples/text_headers.py)、[block_start_markers](../examples/block_start_markers.py)、[versioned_block_rows](../examples/versioned_block_rows.py)。検証の分担は[Validation](VALIDATION_FLOW.md)を参照してください。
