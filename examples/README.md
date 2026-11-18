# 実行例一覧

すべてプロジェクトのルートで実行します。Pythonの前に`.venv/Scripts/`等を付けるか、仮想環境を有効化してください。

全30個のexampleについて、実行コマンド・主要クラス・確認範囲をまとめた[実行例とクラスの対応表](../docs/EXAMPLE_CLASS_MAP.md)も参照してください。クラス名から実行例を探す逆引き表を含みます。

| コマンド | 見ることができる機能 | 出力先 |
|---|---|---|
| `python main.py outputs/demo` | 生データ→加工→保存→解析→再解析→CSV帳票 | 指定先の3データファイル |
| `python -m View.end_to_end outputs/demo-jsonl --report-format jsonl` | 同じ処理からJSONL帳票 | 指定先 |
| `python main.py outputs/demo-xlsx --report-format xlsx` | 同じ処理からExcel帳票 | 指定先 |
| `python -m examples.extended_formats outputs/extended --pandas` | キーなしメタ・列名置換・KV・複数行・2表・位置依存入力・版変換・DataFrame | 指定先 |
| `python -m examples.storage_locks` | 保存先の設定・単独入出力・共有編集・.lockの寿命と例外時の削除 | 一時領域。終了時に削除 |
| `python -m examples.shared_editing outputs/shared` | 共有管理領域・通常編集・強制引継ぎ・失効後保存拒否 | 指定先 |
| `python -m examples.versioned_files outputs/versioned-files` | YAMLの版別テンプレート・Rowsのmetaキャスト・属性8行 | 指定先 |
| `python -m examples.retained_values outputs/retained-values` | 通常Object・現在V4・旧V2で維持項目を保存・再読込 | 入力見本を含む4ファイル |
| `python -m examples.metadata` | CSVの空行・マーカー・固定件数とJSONLで共通のメタ入出力 | outputs/metadata |
| `python -m examples.formats` | JSON/YAML/text/CSV/混在JSONL/dict/合成波形 | outputs/formats |
| `python -m examples.application_services outputs/services` | 保存先とモデルを事前構成したservicesの使い方 | outputs/services |
| `python -m examples.workflow outputs/compat --excel` | 旧版読取・項目保持/廃止・旧版別名保存・外部集約・3種帳票 | 指定先 |
| `python -m examples.excel_reports` | Excelコード方式とテンプレート方式の比較 | outputs/excel |

全工程と互換保存の例は既存出力先を上書きしません。別名の出力先を指定してください。services例も未作成の出力先を指定します。形式別・Excel単体例は合成出力先を使う実験用です。実データをこの場所へ置かないでください。

examplesでは学習のため、モデル定義・組立て・printを近くに置いています。業務へ採用する場合はDomain/DataManager/UseCase/Viewの対応する責務へ移してください。実際の4レイヤ構成はmain.pyから始める例です。

これ以前に作った例もreference/previous_projectsに残しています。古い例には旧importや元々の不整合があるため、この一覧の現構成向け例から使ってください。テンプレート、既存の合成出力ファイルも参照保管しています。

追加例の入力はsample_data/extendedの人工データです。extended_formatsは--pandasを省けば基本依存だけで動きます。共有編集例はローカルの動作確認であり、SMBの実機検証を代替しません。

命名と共通I/Fは[FILE_INTERFACES.md](../docs/FILE_INTERFACES.md)を参照してください。例のProjectFilesは用途別の構成をまとめた値であり、モデルごとのServiceクラスを要求するものではありません。


CSV設定の全項目・条件とa〜gの例は[CSV設定ガイド](../docs/CSV_OPTIONS.md)を参照してください。

CSVのa〜gはcsv_layouts.pyのsample_a〜sample_gを参照してください。各関数に設定と入出力をまとめ、`python -m examples.csv_layouts outputs/csv-g --pattern g`のように単独実行もできます。


AA・AAAの二段形式と末尾空セルは[二段CSVの使い方](../docs/TWO_TABLE_CSV.md)を参照してください。


検証の担当と設定APIの整理は[処理と検証の整理](../docs/VALIDATION_FLOW.md)を参照してください。項目宣言型CSVと版変換は`python -m examples.versioned_csv outputs/versioned-csv`で実行できます。


JSONL・KV・BlockRowsの設定整理と移行方法は[各形式の設定](../docs/FORMAT_OPTIONS.md)を参照してください。

## コメント付きCSV

`python -m examples.csv_comments`でi〜i5（iii_1を含む）を個別の関数から読み込みます。設定の違いと自由文からのメタ抽出は[説明](../docs/CSV_COMMENTS.md)を参照してください。

V0 BlockRowsとV1 JSONL、版ごとのメタ名・版キー、単一/混在モデルの自動登録は[版付きRowsの構成](../docs/VERSIONED_ROWS.md)を参照してください。実行例はexamples/versioned_block_rows.pyです。

config 0→Config.version→V1 JSONL→V0別名保存に絞った実行例は[版キー名のサンプル](../docs/VERSION_KEY_NAMES.md)を参照してください。コードはexamples/version_key_names.pyです。

YAMLのルートlist、メタ付き一覧、V2/V3だけの版変換は[YAML Rowsの使い方](../docs/YAML_ROWS.md)を参照してください。実行例はexamples/yaml_rows.pyです。

j.csvのNUMBER/COUNT二表と末尾Flagを扱い、V1の混在JSONLへ変換する例は[専用CSVと版変換](../docs/NUMBER_COUNT_CSV.md)を参照してください。


## 保存先とロックの後始末を単体で確認する

プロジェクトのルートから、ほかのサンプルの準備をせずに実行できます。依存ライブラリはルートREADMEの手順でインストールしてください。

```powershell
python -m examples.storage_locks
```

この例自身が小さな入力データを用意し、次の順序で結果を表示します。

1. 入力JSONを読み、入力側に補助ファイルが増えないことを確認。
2. 保存領域外でJSONLを保存・追記・再読し、処理後に.lockが残らないことを確認。
3. sharedをデータ保存先として一度設定し、配下で同じ管理場所を使うことを確認。
4. ロック中のapplication_control/guards内のファイル名、取得日時・ユーザー・端末・PID・取得ID・対象一覧・用途のJSONと、解放後に空になる様子を表示。
5. 同一プロセス内の別Workspaceで二重編集の拒否と、別の解析への保存を確認。編集終了後に所有者情報を削除。
6. 意図的な例外でも一時ガードが削除されることを確認。
7. サンプルの残存ガードを作り、保存領域の利用開始時に削除。
8. 清掃中も使用中のガードと編集者情報を保護。
9. 終了時にも残存ガードを削除し、最後の配置を表示。

最後に「残った.lockは0件、管理場所はshared直下の一か所です」と表示します。引数なしでは一時ディレクトリを使い、実行終了時にサンプル全体を削除します。

実際の生成ファイルを確認する場合は、新規フォルダを指定します。

```powershell
python -m examples.storage_locks outputs/storage-locks-demo
```

指定したフォルダにはinput・standalone・sharedが残ります。shared内のstorage.jsonと空の管理フォルダは正常な状態です。既存フォルダは上書きしません。再実行時は別名の新規フォルダを指定してください。単独利用も確認する例なので、既存の保存領域の外に作成してください。

コードは[storage_locks.py](storage_locks.py)、通常の設定・旧領域の移行手順は[共有編集](../docs/SHARED_EDITING.md)を参照してください。この例はローカルの動作確認であり、SMB・複数端末の実機検証ではありません。強制引継ぎは既存のshared_editing例で確認できます。

既存の保存領域のガードだけを整理する保守コマンドは`python -m View.storage 保存先 --cleanup`です。使用中・権限不足・対象外は理由付きで残します。詳しくは[残存ガードの清掃](../docs/SHARED_EDITING.md#残存ガードの清掃)を参照してください。


## HDF5の行一覧

```powershell
python -m examples.hdf5_rows outputs/hdf5-rows
```

[hdf5_rows.py](hdf5_rows.py)でdictの保存・BaseModelへの復元、メタattrs、Noneの保持、
CSV V0⇔HDF5 V1のキャストを確認できます。h5pyが必要です。
子モデル一覧の追記・部分読取・分割読取も確認します。出力は5ファイルで、保存先は未作成のフォルダを指定します。[格納構造と制約](../docs/HDF5_ROWS.md)も参照してください。


## AppContext・Session・Files

```powershell
python -m examples.application_sessions
```

ログインの利用者選択、前準備での不足設定の補完、Presetsによる加工・解析、Sessionへの反映、差分保存を実行します。
引数なしは一時フォルダで実行します。`outputs/application-sessions`など新規フォルダを指定すると5つのデータファイルと共有管理場所を残します。
[実行例](application_sessions.py)、[模擬画面](../View/session_flow.py)、[構成と寿命の説明](../docs/APPLICATION_SESSIONS.md)を参照してください。
