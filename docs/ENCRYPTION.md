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

## 外部エディタで利用者一覧を編集する

```mermaid
flowchart TD
    Start[Viewで編集開始] --> Owner[AccountEditorで編集権を取得]
    Owner --> Plain[AccountFilesで復号し端末の一時CSVへ]
    Plain --> Editor[外部エディタを起動]
    Editor --> Done[Viewで完了を受け取る]
    Done --> Validate[CSV・UserModel・ID重複を検証]
    Validate -->|失敗| Editor
    Validate -->|成功| Commit[元ファイルの変更と編集権を確認]
    Commit --> Encrypt[原文を暗号化しアトミック置換]
    Encrypt --> Close[一時CSVを削除・編集権を解放]
```

AccountEditor.openは作業全体を囲みます。launchはWindowsでメモ帳を起動し、戻りを待ちません。Linuxなどでは実行ファイルと引数の一覧をcommandへ渡します。パスは末尾に追加し、シェルは介しません。

検証に使ったbytesをそのまま保存するため、列順・引用・改行・BOMをdumpで作り直しません。UTF-8のBOMあり・なしを扱います。パスワードを取得する機能と、ログインの利用者選択・認証は別です。

### CLIで操作する

共有領域に暗号化済みのaccounts/user.csvがある場合：

```powershell
python -m View.account_editor D:/analysis-data/accounts
```

メモ帳で保存・終了してからCLIでEnterを押すと検証・反映します。openは再起動、cancelは取消です。検証エラーでは元ファイルを保ち再編集できます。元ファイルの変更や編集権失効では反映を中止し、開き直します。強制引継ぎは所有者を確認したうえで--forceを使います。

### GUIのボタンへ接続する

画面管理側がExitStackを保持し、編集開始時に次を実行します。

```python
editor = editing_scope.enter_context(
    AccountEditor.open(accounts_directory, password=password),
)
editor.launch()
```

完了ボタンでeditor.applyを呼びます。AccountEditValidationErrorならエラー表示だけを行い、scopeを閉じずに再編集します。成功・取消・画面終了ではediting_scope.closeを呼びます。メモ帳のプロセス終了だけを保存の確定条件にはしません。実GUIそのものはこのプロジェクトに含めていません。

## 実装と制約

| ファイル | 担当 |
|---|---|
| [encryption.py](../DataManager/encryption.py) | 平文・暗号文の変換と認証 |
| [repositories.py](../DataManager/repositories.py) | 暗号を含むロック・保存手順 |
| [external_editing.py](../DataManager/external_editing.py) | 一時CSV、同じbytesの検証・保存、元ファイルの変更検出 |
| [accounts.py](../DataManager/accounts.py) | user.csvの構成とIDの一意性 |
| [account_editing.py](../UseCase/account_editing.py) | 編集権、起動、再試行可能な検証エラー |
| [View/account_editor.py](../View/account_editor.py) | 完了・再編集・取消の模擬操作 |

ファイルの暗号形式は版1で、scrypt（n=2^17、r=8、p=1）から32byte鍵を導出し、AES-256-GCMを使います。毎回16byte saltと12byte nonceを生成し、識別ヘッダも認証します。業務データのversionとは独立です。方式の詳細は[cryptographyのAEAD](https://cryptography.io/en/stable/hazmat/primitives/aead/)と[鍵導出](https://cryptography.io/en/stable/hazmat/primitives/key-derivation-functions/)を参照してください。

暗号化はファイル全体をメモリで処理し、鍵導出にも計算・メモリを使います。大容量の波形向けには今回の方式を重ねません。鍵のローテーション・既存暗号形式との互換・平文の一括移行は未実装です。

編集用平文は既定で端末の一時領域へ作り、正常・取消・通常例外で削除します。強制終了・電源断・エディタによるファイル占有では残ることがあり、完全消去は保証しません。Windowsでは一時領域のアクセス権を継承し、POSIXではファイルを0600で作成します。一時領域を指定する場合も共有データの隣を避け、端末側の管理場所を選んでください。
