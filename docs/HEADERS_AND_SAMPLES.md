# ヘッダを含む形式の入口

本文へ属する情報か、文書全体のメタかを先に決めます。どちらも保存したい場合は、元の配置を扱うSerializerと値のモデルを分けます。

| 入力 | 値の置き先 | 設定・実装 |
|---|---|---|
| CSV先頭の既知key-value / 値だけ | RowsDocument.metadata | [CsvHeaderOptions](CSV_OPTIONS.md) |
| CSV先頭の不定key-value | RowsDocument.metadata | [CsvKeyValueHeaderOptions](CSV_OPTIONS.md) |
| CSV説明文中の特定情報 | RowsDocument.metadata | [用途別コメント抽出](CSV_COMMENTS.md) |
| KVコメント内の日時・版・保存先 | Objectの通常フィールド | [KvOptionsのヘッダ指定](FORMAT_OPTIONS.md) |
| 複数行BlockRowsのヘッダ | RowsDocument.metadata | [BlockRowsOptions.metadata](FORMAT_OPTIONS.md) |
| JSONL先頭 | 形式メタと利用者メタを分離 | [メタ情報](METADATA.md) |
| 波形のテキストヘッダ | WaveformDocument.metadata | [注入する読取・出力処理](WAVEFORM_VERSIONS.md) |

日付だけの行など、入力にキーがない場合は外から名前を与えます。version0のような連結も読み方を明示します。ヘッダの値を使って本文の列数・件数を決める専用形式は、Serializerの中でその依存順を扱います。

動作例：[text_headers.py](../examples/text_headers.py)、[csv_layouts.py](../examples/csv_layouts.py)、[versioned_block_rows.py](../examples/versioned_block_rows.py)。
