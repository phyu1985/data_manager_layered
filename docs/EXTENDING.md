# 新しい形式を追加するとき

まず「書式が違う」「値の意味が変わった」「ファイルの組合せが違う」を分ける。保存するBaseModelの数だけRepository / Serviceを作る必要はない。

| 変更内容 | 変更先 |
|---|---|
| delimiter・列名・既知ヘッダの違い | 既存Serializerの設定 |
| 独自の位置指定・複合表・コメント抽出 | 専用Serializer。通常のCSV処理は委譲して再利用 |
| V0の名前をV1へ改名・値を補完 | VersionConverterのupcast / downcast |
| 現在モデルと独自文書の組立て | codec |
| フォルダや保存ファイル名の違い | Files / 保存レイアウト |
| 加工・解析の計算 | Domain。UseCaseが入力を組立てて結果を反映 |
| 新しい帳票 | Report / Itemの組立てと出力先 |

## 追加の順序

1. 入力例と保存時の仕様を決める。空値・列名・メタ・件数・終端を確認する。
2. 既存設定で表現できるか確かめる。レアな書式のために全利用者へ多数のoptionを増やさない。
3. 専用Serializerなら既存と同じ契約へ合わせ、パスやロックを持たせない。
4. raw Repositoryへ拡張子を登録し、版変換が必要なら辞書のcastを接続する。
5. 現在モデルのcodecとFilesへつなぎ、既存ファイルを残して別名へ出力・再読する。

保存できない値を暗黙に文字列化したり、未知の版・型を項目の形から推測したりしない。エラーは呼出側へ返し、必要な規則を明示する。

## 対応する実例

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

共通のCSV処理などは委譲して再利用し、入力固有の分岐は専用Serializerへ閉じる。架空のバイナリ仕様を実ファイル対応済みとして扱わない。実行コマンドは[実行例一覧](EXAMPLE_CLASS_MAP.md)、責務は[設計](ARCHITECTURE.md)を参照する。
