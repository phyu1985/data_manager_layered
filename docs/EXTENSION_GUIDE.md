# 拡張サンプルの読みどころ

実装方針は[拡張の判断](EXTENDING.md)へ集約しています。このページでは近い入力形式から読むコードを選びます。

| やりたいこと | 読むサンプル | 着目する境界 |
|---|---|---|
| 既知のメタ・古い列名・列名なしCSV | [csv_layouts](../examples/csv_layouts.py) | パターンごとの設定 |
| #コメントと列名の区別 | [csv_comments](../examples/csv_comments.py) | 通常CSV設定と専用抽出 |
| 二つのCSV表を一ファイルへ | [two_table_csv](../examples/two_table_csv.py) | 上下のSerializerを合成 |
| 二つのモデルと末尾Flag | [number_count_csv](../examples/number_count_csv.py) | 専用書式→タグ付きdict→現在モデル |
| 複数行を一レコードへ | [versioned_block_rows](../examples/versioned_block_rows.py) | root / itemsとメタのcast |
| キーのない位置指定テキスト | [extended_formats](../examples/extended_formats.py) | 専用Serializerの列対応 |
| メタと本文を別の旧キーへ戻す | [versioned_rows](../examples/versioned_rows.py) | castの出力を旧Serializerへ渡す |
| バイナリからHDF5へ | [array_waveform](../examples/array_waveform.py) | ヘッダ注入と配列の版変換 |
| 7〜8ファイルとPresets | [analysis_bundle](../examples/analysis_bundle) | Filesへ入出力の対応付けを集約 |

一般的な処理を委譲できる部分は再利用し、入力固有の分岐はその形式の中へ閉じます。未提示のバイナリなど、サンプルの架空仕様を実ファイル対応済みとして扱わないでください。実行コマンドは[一覧](EXAMPLE_CLASS_MAP.md)を参照してください。
