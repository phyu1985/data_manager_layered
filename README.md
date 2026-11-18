# DataManager・解析・Excel帳票の統合サンプル

Python 3.12以上 / Pydantic v2。生データの読取から加工、解析、再解析、互換保存、帳票出力までを、4つのトップレイヤで扱うプロジェクトです。

自作モジュールをインストールする必要はありません。`src`フォルダ、`pip install -e .`、`PYTHONPATH`の指定は使いません。外部ライブラリだけをrequirementsからインストールし、このフォルダをカレントディレクトリにして実行します。

```text
data_manager_layered/
├── main.py              # Viewを起動する入口
├── View/                # 引数・表示。UseCaseを呼ぶ
├── UseCase/             # 加工→保存→解析→再解析→帳票という手順
├── Domain/              # 処理用モデル、計算、帳票明細の組立て
├── DataManager/          # Repository、Serializer、版変換、保存先、Excelエンジン
├── examples/             # 形式別・サービス・旧版保存・Excel単体の実行例
├── sample_outputs/       # 各実行例の出力見本（Gitへ含める）
├── sample_data/          # 機密情報を含まない合成CSV
├── docs/                 # 現構成の設計・流れ・使い方・制約
├── tests/                # 動作・境界・排他・Excelの回帰テスト
├── typecheck/            # 型推論と誤入力検出の確認用コード
├── tools/                # 検証用スクリプト
└── reference/            # 元プロジェクトと以前の説明・図・実行例の保管
```

Rowsのメタ型は構築時のmetadata_modelで固定できます。文書はload_document / save_documentへ直接渡します。

ObjectとRowsの共通構成は[版付きRepositoryとcodec](docs/VERSIONED_CODECS.md)を参照してください。
実行例: `python -m examples.versioned_codecs outputs/versioned-codecs`。

Repository・ServiceのAPI変更と設定の適用範囲は、[整合性と移行](docs/INTERFACE_CONSISTENCY.md)を参照してください。
実行例: `python -m examples.repository_interfaces outputs/repository-interfaces`。

新しい解析一式の構成は[保存構成・配列・Presets](docs/ANALYSIS_STORAGE.md)を参照してください。
V0バイナリ⇔V1 HDF5は共通文書を扱うSerializerを直接接続します。[版付き波形](docs/WAVEFORM_VERSIONS.md)と[DataFrame読取](docs/FRAME_AND_PRESETS.md)の実行例も追加しています。

同じキーの行一覧も[HDF5へ保存](docs/HDF5_ROWS.md)できます。本文は列ごとのdataset、メタはattrsを基本とし、子モデル一覧・部分／分割読取・アトミック追記も扱えます。通常・版付きRepositoryで呼び方を揃えています。

[AppContext・Session・Filesの模擬例](docs/APPLICATION_SESSIONS.md)では、ユーザー選択から前準備・加工・解析へ状態を引き継ぎます。実行は`python -m examples.application_sessions`です。

## 最初に動かす（PowerShell）

このREADMEがあるフォルダで実行します。仮想環境を有効化しない場合も、以下のようにPythonの場所を直接指定できます。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe main.py outputs/first-run
.\.venv\Scripts\python.exe main.py outputs/excel-run --report-format xlsx
```

`requirements-dev.txt`はExcelと検証ツールを含みます。実行だけなら`requirements.txt`、Excelは`requirements-excel.txt`、DataFrameは`requirements-pandas.txt`、HDF5は`requirements-hdf5.txt`を使います。

全工程の例は、未作成の出力先を指定します。同じ出力先を指定すると、既存データ保護のためエラーになります。`outputs/first-run`には設定YAML・測定JSONL・選択した帳票の3ファイルができます。保存領域のstorage.jsonとapplication_controlが作られます。解析フォルダへ個別の.lockを並べず、処理中だけ使うガードを管理領域へ集約し、解放時に削除します。

## 普通のimportで呼ぶ

```python
from UseCase.analysis import AnalysisWorkspace
from Domain.models import AnalysisPresets
from DataManager import ObjectRepository, RowsRepository
```

入口から動かすなら`python main.py 出力先`または`python -m View.end_to_end 出力先`です。`python View/end_to_end.py`のようなレイヤ内ファイルの直接実行は対象外です。`View`など大文字小文字を含めて同じ名前でimportしてください。

## 読む順番

まず[保存構成・配列・Presets](docs/ANALYSIS_STORAGE.md)で、AnalysisFilesとRepositoryの役割を確認してください。[旧FileServiceの説明](docs/FILE_INTERFACES.md)は互換用です。

1. [何を狙った構成か・依存方向・クラス図](docs/ARCHITECTURE.md)
2. [加工から再解析・帳票までの手順とコードの対応](docs/WORKFLOW.md)
3. [ファイル一覧・旧構成からの移動先](docs/FILE_LAYOUT.md)
4. [すべての実行例と出力の見方](examples/README.md)
5. [版互換・独自形式を追加する場所](docs/EXTENDING.md)
6. [検証結果と、実運用までに残っていること](VALIDATION.md)
7. [拡張形式・Rows版変換・DataFrameの使い方](docs/EXTENSION_GUIDE.md)
8. [保存領域の初期化・共有編集権・強制引継ぎ](docs/SHARED_EDITING.md)
9. [CSV・JSONL・YAML共通のメタ情報API](docs/METADATA.md)
10. [各形式の詳しい仕様・オプション・波形の接続](docs/FORMATS.md)
11. [FileService・YAMLテンプレート・meta版変換・属性ブロック](docs/TEMPLATES_AND_VERSIONS.md)
12. [元の説明資料・構成図・サンプルの一覧](reference/README.md)

クラスごとの動作を確認したい場合は、[実行例とクラスの対応表](docs/EXAMPLE_CLASS_MAP.md)から実行コマンドを探せます。現行examplesの全30入口と、クラス名からの逆引きを掲載しています。

## 検証

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\pyright.exe
.\.venv\Scripts\python.exe tools/check_negative_types.py
.\.venv\Scripts\python.exe tools/check_release.py
```

GitHub Actionsにも同じ手順と全実行例のスモークテストを設定しています。`reference`は参照保管用で、現在のテスト・型チェック対象には含みません。

実業務のモデル・独自形式・機密の波形境界規則は収録していません。サンプル計算を実際の加工・解析へ置き換える場所はDomainです。実運用上の制約を[こちら](docs/LIMITATIONS.md)に明記しています。公開ライセンスは未設定です。GitHubへ公開する際の利用条件は所有者が決定してください。

共有の解析データを使う場合、データ保存先を `python -m View.storage D:/analysis-data` または `Storage.select(root)` で一度設定してください。以後は配下の出力先を指定するだけです。全工程の例では `--storage-root D:/analysis-data` で初回設定を兼ねられます。旧領域は全クライアント停止・更新後に `python -m View.storage 保存先 --upgrade` で移行します。AnalysisWorkspaceは初期化済み領域を必須にします。アプリが起動ごとに別の管理領域を作る方式ではありません。強制編集の例は`python -m examples.shared_editing outputs/shared`です。

本体入口は保存領域の利用開始・終了時に残存ガードを清掃します。保守で実行する場合は `python -m View.storage 保存先 --cleanup` を使います。使用中のガードや編集者情報を保護し、残ったパスと理由を表示します。[清掃の対象と結果](docs/SHARED_EDITING.md#残存ガードの清掃)を参照してください。


追加ヘッダ・半角スペース区切り・modelsの設定と単独の版変換例は、[ヘッダと版変換の実行例](docs/HEADERS_AND_SAMPLES.md)を参照してください。


CSV設定の全項目・条件とa〜gの例は[CSV設定ガイド](docs/CSV_OPTIONS.md)を参照してください。


AA・AAAの二段形式と末尾空セルは[二段CSVの使い方](docs/TWO_TABLE_CSV.md)を参照してください。


検証の担当と設定APIの整理は[処理と検証の整理](docs/VALIDATION_FLOW.md)を参照してください。項目宣言型CSVと版変換は`python -m examples.versioned_csv outputs/versioned-csv`で実行できます。


JSONL・KV・BlockRowsの設定整理と移行方法は[各形式の設定](docs/FORMAT_OPTIONS.md)を参照してください。

版付きRowsの単一/混在モデル登録、V0 BlockRowsとV1 JSONL、版ごとのメタ・版キーの扱いは[版付きRowsの構成](docs/VERSIONED_ROWS.md)を参照してください。

YAMLのルートlist、メタ付き一覧、V2/V3だけの版変換は[YAML Rowsの使い方](docs/YAML_ROWS.md)を参照してください。実行例はexamples/yaml_rows.pyです。

j.csvのNUMBER/COUNT二表と末尾Flagを扱い、V1の混在JSONLへ変換する例は[専用CSVと版変換](docs/NUMBER_COUNT_CSV.md)を参照してください。
