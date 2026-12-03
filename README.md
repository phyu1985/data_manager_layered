# DataManager・解析・帳票の統合例

Python 3.12以上 / Pydantic v2。生データの読取から加工・解析・再解析・帳票出力までを、View / UseCase / Domain / DataManagerで分担します。

## まず動かす

このREADMEのあるフォルダで実行します。自作パッケージのインストールやPYTHONPATHの変更は不要です。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe main.py
.\.venv\Scripts\python.exe main.py outputs/excel-run --report-format xlsx
.\.venv\Scripts\python.exe -m examples.application_sessions
```

引数なしで一時領域にサンプルを出力します。結果を残す場合は、Excelの例のように未作成の出力先を指定します。main.pyは設定YAML・測定JSONL・帳票の3ファイルと共有管理情報を作成します。Session例は利用者選択→前準備→加工→解析を模擬します。

## 必要な資料を選ぶ

| 目的 | 資料 |
|---|---|
| 構成・責務・依存方向 | [設計](docs/ARCHITECTURE.md) → [全工程](docs/WORKFLOW.md) |
| グループの編集権とinfo・進捗 | [グループの処理例](docs/BATCH_PREPARATION.md#データグループとinfo進捗) |
| 複数対象を一覧から逐次加工 | [一括読込・選択・保存](docs/BATCH_PREPARATION.md) |
| FilesとSessionの役割・保存の流れ | [FilesとSessionの設計メモ](docs/FILES_AND_SESSIONS.md) |
| 画面間で状態を渡す | [AppContext・Session・Files](docs/APPLICATION_SESSIONS.md) |
| 読込・保存・メタのAPI | [形式とRepository](docs/FORMATS.md)、[メタ情報](docs/METADATA.md) |
| 旧版の読込・出力 | [codecと版変換](docs/VERSIONED_CODECS.md) |
| 暗号化・メモ帳での編集 | [暗号化と外部編集](docs/ENCRYPTION.md) |
| 共有保存先・編集権 | [共有編集](docs/SHARED_EDITING.md) |
| 動く例を探す | [実行例と主要クラス](docs/EXAMPLE_CLASS_MAP.md) |
| 配置・拡張箇所 | [フォルダ構成](docs/FILE_LAYOUT.md)、[拡張方針](docs/EXTENDING.md) |
| 検証・残る制約 | [検証結果](VALIDATION.md)、[制約](docs/LIMITATIONS.md) |

形式別の詳細は[CSV](docs/CSV_OPTIONS.md)、[JSONL・KV・BlockRows](docs/FORMAT_OPTIONS.md)、[YAML Rows](docs/YAML_ROWS.md)、[HDF5 Rows](docs/HDF5_ROWS.md)、[波形](docs/WAVEFORM_VERSIONS.md)、[YAMLテンプレート](docs/TEMPLATES_AND_VERSIONS.md)を参照してください。

工事単位の排他と確定後の参照は [PROJECT_STORAGE](docs/PROJECT_STORAGE.md)、文字コードの自動読込・互換出力は [TEXT_ENCODING](docs/TEXT_ENCODING.md) にまとめている。

## 依存と起動方法

| requirements | 用途 |
|---|---|
| requirements.txt | 通常の入出力・加工解析 |
| requirements-excel.txt | Excel帳票 |
| requirements-pandas.txt | DataFrame変換 |
| requirements-hdf5.txt | HDF5 |
| requirements-encryption.txt | Object / Rowsの暗号化 |
| requirements-gui.txt | PySide6で編集セッションを引き継ぐ実行例 |
| requirements-dev.txt | 上記と検証ツールをまとめて導入 |

レイヤを先頭とする絶対importを使います。起動はルートのmain.pyまたはpython -mです。

```python
from DataManager import ObjectRepository, RowsRepository
from UseCase.analysis import AnalysisWorkspace
```

共有領域は一度`python -m View.storage D:/analysis-data`で設定します。以降は配下の作業先を指定します。詳細は[共有編集](docs/SHARED_EDITING.md)へ。

## 検証

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\pyright.exe
.\.venv\Scripts\python.exe tools/check_negative_types.py
.\.venv\Scripts\python.exe tools/check_release.py
```

CIは[checks.yml](.github/workflows/checks.yml)記載の検証と代表例を実行します。全実行例の対応は[一覧](docs/EXAMPLE_CLASS_MAP.md)へ。
`reference`は[過去資料](reference/README.md)で、現行テスト・型チェックの対象外です。実業務のモデル・機密仕様・実認証は含みません。公開ライセンスは未設定です。
