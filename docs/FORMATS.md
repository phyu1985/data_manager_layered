# 形式とRepositoryの選び方

ファイルの形でRepositoryを選び、物理的な書式はSerializerへ任せます。モデルごとのRepositoryは増やしません。

| 扱う値 | Repository | 主な形式 |
|---|---|---|
| 一つのBaseModel / dict | ObjectRepository | JSON、YAML、KVテキスト |
| レコード一覧 | RowsRepository | CSV、JSONL、YAML、BlockRows、HDF5 |
| 数値配列 | BinaryRepository | NPZ |
| V0のメタと波形配列 | WaveformRepository | 独自バイナリ |
| 版互換付き波形 | VersionedWaveformRepository + BinaryRepository | V0バイナリ、V1 HDF5 |
| 読み戻さない帳票 | ReportRepository | Excel、CSV、JSONL |

版互換が必要ならObject / Rowsにも対応するVersioned…Repositoryを組み合わせます。現在モデルは一つとし、過去の構造は辞書のcastで吸収します。

## 基本操作

| 操作 | Object | Rows |
|---|---|---|
| load(path) | 構成したモデル / dict | 構成した行のlist |
| save(path, value) | 一つの値を保存 | 行一覧を全件保存 |
| load_document / save_document | なし | 利用者メタと行を一緒に扱う |

通常・版付きともloadの役割は同じです。Objectで維持項目などをまとめたい場合は、アプリ側の文書型とcodecを構成します。拡張子からSerializerを選ぶため、同じ`.yaml`でもObjectとRowsは利用するRepositoryで区別します。

保存は既存ファイルを既定で置換しません。置換する場合は`overwrite=True`を明示します。base_directoryからの相対パスと絶対パスを扱えます。

Object / Rowsの暗号化は構成時にencrypted=True、操作時にpasswordを指定します。詳しくは[暗号化と外部編集](ENCRYPTION.md)を参照してください。

## 形式ごとの違い

| 形式 | メタ・入れ子・制約 | 詳細 |
|---|---|---|
| Object YAML | テンプレート、コメント、維持項目の配置 | [テンプレート](TEMPLATES_AND_VERSIONS.md) |
| CSV | ヘッダのメタ、列名置換。listを暗黙に文字列化しない | [CSV設定](CSV_OPTIONS.md) |
| JSONL | 形式メタと利用者メタを分離。混在モデルに対応 | [JSONL設定](FORMAT_OPTIONS.md) |
| Rows YAML | ルートlistまたはmetadata/rows。入れ子を保持 | [YAML一覧](YAML_ROWS.md) |
| BlockRows | 複数行で一要素。子の属性一覧へ対応付け | [ブロック設定](FORMAT_OPTIONS.md) |
| HDF5 Rows | 列ごとのdataset、部分読み込み、Noneの保持 | [HDF5一覧](HDF5_ROWS.md) |
| 波形 | メタの版変換と配列の保存を分離 | [波形](WAVEFORM_VERSIONS.md) |

Object JSONはJsonDumpOptionsでby_alias=False、indent=2、ensure_ascii=Falseを指定できます。JSONLは1件1行のためindentを持ちません。

独自書式は[拡張の判断](EXTENDING.md)、動かす入口は[実行例一覧](EXAMPLE_CLASS_MAP.md)を参照してください。
