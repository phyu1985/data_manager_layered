# 二種類の行と末尾Flag：j.csv

j.csvは通常のCSV設定へ例外を増やさず、NumberCountCsvSerializerで読む形式です。V0の二つの表をタグ付き行一覧へ変換し、V1のJSONLではNumberModel / CountModelとして扱います。

| 部分 | 規則 |
|---|---|
| メタ | version、number、count |
| NUMBER_TABLE | number件。見出しと本文の列数が一致 |
| COUNT_TABLE | count件。本文だけにあるindexへ明示的に列名を付ける |
| コメント | SAMPLEなどを表と区別 |
| 末尾Flag | Noneなら省略、0・1なら末尾へ出力 |

表の列分割は標準csvモジュールを使い、カンマ直後の書式用空白を除きます。名前内部と引用符内の空白は保持します。Footerや表順の規則はこの形式の中に閉じ、CsvOptionsの全利用者へ要求しません。

## 版付きの接続

```mermaid
flowchart LR
    A[V0 CSV] --> B[用途別Serializer]
    B --> C[メタとタグ付きdict行]
    C --> D[cast / codec]
    D --> E[NumberModel または CountModel]
    E --> F[V1 JSONL]
```

VersionedRowsRepository.for_modelsのmodel_tagsへ両モデルを登録します。upcast / downcastは行キーとメタを変換し、V0出力は各表へ振り分けます。JSONLのmodelsは登録表から記録されます。

実行例：[number_count_csv.py](../examples/number_count_csv.py)。V0入力→V1保存→V0別名出力と再読を一つの流れで確認します。

```console
python -m examples.number_count_csv outputs/number-count-csv
```
