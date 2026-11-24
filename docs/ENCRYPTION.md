# 暗号化入出力と外部編集

Object / RowsのRepositoryに`encrypted=True`を指定し、操作ごとにpasswordを渡します。Serializerとcastは変更せず、ファイル全体のbytesを入出力境界で暗号化・復号します。Waveformの既存機構とは別です。

```powershell
python -m pip install -r requirements-encryption.txt
python -m examples.encrypted_editing outputs/encrypted-editing
```

例のパスワードは人工データ専用です。通常の利用ではViewで入力し、設定ファイル・保存モデル・プロセス引数へ書き込みません。

## 通常・版付きの呼び方

```python
repository = ObjectRepository(
    model=Settings,
    base_directory=directory,
    encrypted=True,
)
repository.save("settings.json", value, password=password)
value = repository.load("settings.json", password=password)
```

Rowsのload / save / load_document / save_document / iter_documents / append / update_documentも同じpasswordを受け取ります。版付きは、raw Repositoryにencrypted=Trueを指定し、VersionedObjectRepository / VersionedRowsRepositoryの操作へpasswordを渡します。with_jsonl_models / for_versionでも暗号化構成を維持します。

| 条件 | 動作 |
|---|---|
| encrypted=True、passwordなし・空文字 | 保存前にエラー。平文へ切り替えない |
| encrypted=False、passwordあり | 構成エラー |
| パスワード誤り・破損・改ざん | FileEncryptionError。既定値へ読み替えない |
| 暗号化ファイルへの上書き | 既存内容を同じパスワードで復号できることも確認 |
| 平文ファイルを暗号化構成で開く | エラー。自動移行しない |
| 暗号化JSONLのappend_jsonl | 拒否。全件を置換するappendを使う |
| YAMLテンプレート | 従来どおり平文。出力ファイルだけを暗号化 |
| 暗号化HDF5の範囲読取 | 全体を復号後に選択。直接datasetを読む性能上の利点はなくなる |

拡張子は元の`.csv / .json / .yaml`などを維持し、構成で暗号化を識別します。暗号化ファイルは通常のCSVとして直接開けません。旧FileServiceはパスワード引数を中継しないため、この機能はRepository / Filesから使います。

## 外部エディタで行文書・テキストを編集・参照する

| 対象 | 編集 | 読み取り専用で参照 | applyの戻り値 |
|---|---|---|---|
| RowsRepository / VersionedRowsRepository のテキスト形式 | edit_rows(repository, path) | view_rows(repository, path) | 本文とメタを持つRowsDocument |
| メモなどのテキストファイル | edit_text(path, encoding="utf-8") | view_text(path) | デコード済みの文字列 |

RowsではCSV・JSONL・YAMLやRepositoryに登録済みのテキスト形式を使えます。HDF5などのバイナリ形式は通常のRepository操作で扱います。版付きRowsでは保存版の原文を開き、反映前に現在のモデルへ復元できることを確認します。

```python
from UseCase.external_editing import edit_rows, edit_text, view_rows, view_text

# repository は対象の保存形式・行モデル・メタモデルで構成済み
with edit_rows(repository, "readings.csv") as editor:
    editor.launch()
    input("エディタで保存して閉じてからEnterを押してください。")
    document = editor.apply()

with edit_text(notes_path, encoding="utf-8-sig") as editor:
    editor.launch()
    input("エディタで保存して閉じてからEnterを押してください。")
    text = editor.apply()

with view_rows(repository, "readings.csv") as viewer:
    viewer.launch()
    input("エディタを閉じてからEnterを押してください。")

with view_text(notes_path) as viewer:
    viewer.launch()
    input("エディタを閉じてからEnterを押してください。")
```

launchはWindowsでメモ帳を起動し、すぐに戻ります。他の環境では実行ファイルと引数の一覧をcommandへ渡します。作業用パスは引数の末尾に付きます。暗号化されたRowsではRepositoryにencrypted=Trueを設定してpasswordを渡します。テキストではedit_text / view_textにencrypted=Trueとpasswordを渡します。

反映では、編集後の原文を検証してからアトミックに置換するため、列順・引用・改行・BOMが保たれます。ExternalEditValidationErrorでは同じ作業コピーを修正して再試行できます。原本が更新・削除された場合や編集権が失効した場合は、作業を開き直してください。設定済みの共有領域では編集権を取得し、単独ファイルの編集では反映時にファイルロックと原本の変更確認を使います。

参照では読み取り専用属性を付けた一時コピーを開き、共有の編集権は取得しません。view_rows / view_textの戻り値にはapplyがありません。エディタが別名保存を許可する場合でも、その操作はこの参照経路から原本に反映されません。

GUIでは画面側でExitStackを維持し、edit_rows / edit_textをenter_contextへ渡します。完了ボタンでapplyを呼び、成功・取消・画面終了でExitStackを閉じます。参照の場合はview_rows / view_textを渡し、表示を終えたときに閉じます。

### 利用者一覧のCLI

既存のCLIはuser.csv固有のIDの一意性とパスワードハッシュの検証を引き続き行います。編集ではメモ帳で保存・終了してからEnterを押すと反映し、openで再起動、cancelで取消できます。

引数を省略すると、架空の暗号化CSVを用意して外部エディタで開きます。実際の利用者一覧を開く場合は共有フォルダを指定します。

```powershell
python -m View.account_editor
python -m View.account_editor D:/analysis-data/accounts
python -m View.account_editor D:/analysis-data/accounts --read-only
```

## 実装と制約

| ファイル | 担当 |
|---|---|
| [encryption.py](../DataManager/encryption.py) | 平文・暗号文の変換と認証 |
| [repositories.py](../DataManager/repositories.py) | 形式・モデルに応じた検証とファイル入出力 |
| [external_editing.py](../DataManager/external_editing.py) | 作業コピー、編集権、原本の変更検出と原文の置換 |
| [accounts.py](../DataManager/accounts.py) | user.csvの構成と利用者一覧の検証 |
| [UseCase/external_editing.py](../UseCase/external_editing.py) | 編集・参照の共通窓口とエディタの起動 |
| [View/account_editor.py](../View/account_editor.py) | 利用者一覧の編集・参照CLI |

ファイルの暗号形式は版1で、scrypt（n=2^17、r=8、p=1）から32byte鍵を導出し、AES-256-GCMを使います。毎回16byte saltと12byte nonceを生成し、識別ヘッダも認証します。業務データのversionとは独立です。方式の詳細は[cryptographyのAEAD](https://cryptography.io/en/stable/hazmat/primitives/aead/)と[鍵導出](https://cryptography.io/en/stable/hazmat/primitives/key-derivation-functions/)を参照してください。

暗号化はファイル全体をメモリで処理し、鍵導出にも計算・メモリを使います。大容量の波形向けには今回の方式を重ねません。鍵のローテーション・既存暗号形式との互換・平文の一括移行は未実装です。

編集用平文は既定で端末の一時領域へ作り、正常・取消・通常例外で削除します。強制終了・電源断・エディタによるファイル占有では残ることがあり、完全消去は保証しません。Windowsでは一時領域のアクセス権を継承し、POSIXではファイルを0600で作成します。一時領域を指定する場合も共有データの隣を避け、端末側の管理場所を選んでください。
