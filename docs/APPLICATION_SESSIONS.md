# AppContext・Sessionの実行例

利用者のログインから、前準備・加工・解析・差分保存までを確認する案内である。役割と値の寿命は[FilesとSessionの設計](FILES_AND_SESSIONS.md)、ログインロックの仕組みは[二重ログインを防ぐ設計](LOGIN_SESSION.md)へまとめている。

## コンソールで流れを確認する

```powershell
python -m examples.application_sessions
python -m examples.application_sessions outputs/session-run
```

引数なしでは一時領域で実行して削除する。結果を残す場合は未作成の出力先を指定する。誤ったパスワードの拒否、同一IDの二重ログイン拒否、別IDの同時ログイン、通常・例外終了後の再ログインも確認する。

| 順序 | 確認すること |
|---|---|
| 前準備 | Filesが入力と設定をSessionへ集め、AppContextに同じ参照を登録する |
| 加工・保存 | UseCaseが独立したPresetsで処理し、結果をSessionへ戻してFilesへ保存する |
| 変更なしの再保存 | ファイルを再読・比較し、変更対象がないことを確認する |
| 解析・再解析 | 条件を変更して保存し、同じ条件での再解析では不要な書換えを行わない |
| 作業終了 | Sessionの参照を外して編集権を返し、その後にログアウトする |

同期の[模擬View](../View/session_flow.py)は、作業中の例外も終了として扱う。保存失敗後も同じ作業を続けるGUIでは、画面側で例外を扱い、編集を閉じずに再試行する。

## 利用者一覧を用意して実行する

```powershell
python -m View.password_hash
python -m View.session_flow application.json datasets/sample01 yamada
```

管理者は最初のコマンドでパスワードを非表示で2回入力し、生成された1行を `accounts/user.csv` の `password_hash` 列へ貼り付ける。列は `user_id,name,role,password_hash` であり、Argon2idの文字列にはソルトも含まれる。未設定・不正なハッシュでは、その利用者のログインを拒否する。役割は識別情報として引き継ぎ、役割ごとの操作制限は利用側の画面で実装する。

CSV全体を暗号化している場合は、[外部編集の手順](ENCRYPTION.md)でハッシュを設定し、ログイン時に `--encrypted-accounts` を付ける。CSVの復号パスワードと、利用者のログインパスワードは別に入力する。`View.session_flow` の引数を省略すると、架空の利用者と入力で同じ流れを試せる。

全端末が同じ共有の `accounts_directory` を使う。利用者にはCSVの読取権限を与え、更新は管理者に限定する。`accounts/login_locks/` は利用者がファイルを作成・更新・削除できる必要がある。実SMBでは同時取得・強制終了・回線断後の再取得を別途確認する。接続が切れた場合は作業を閉じ、復旧後に再ログインする。

## PySide6でログインと子画面を確認する

```powershell
python -m pip install -r requirements-gui.txt
python -m View.session_flow_gui
```

1. `yamada` でログインし、「別の窓口で同じIDのログインを試す」を押す。独立したLoginUseCaseからの取得も拒否される。
2. 「前準備を開始」から子画面を開き、加工・解析して保存する。子画面を閉じて戻っても、Sessionと編集権は残る。
3. 「前準備の作業を終了」でSessionと編集権を片付ける。ログインは続くため、同じIDの再試行は拒否される。
4. 「ログアウト」後に再試行すると成功する。確認用ログインも直ちに終了する。

親ウィンドウがログイン用と作業用のExitStackを分けて保持する。ログアウト・ウィンドウ終了では編集権を先に、ログインロックを後に返す。[実装](../View/session_flow_gui.py)

## 解析画面と確認画面の切替えを確認する

```powershell
python -m View.analysis_session
python -m View.analysis_session outputs/gui-session
```

「解析を開始」で編集権を取得し、解析画面と確認画面が同じAppContextを使う。「解析して結果確認へ」で移動し、「解析画面へ戻る」で戻れる。その間は別の窓口からの編集を拒否する。「確認順を保存して完了」または「作業を取り消す」で編集を閉じる。引数を指定した場合は、保存結果を新規フォルダへ残す。[実装](../View/analysis_session.py)

## 保存ファイルの扱い

```text
application.json
accounts/user.csv
datasets/sample01/
    readings.csv          必須の作業用入力
    settings.yaml         不在なら起動設定の初期値をコピー
    measurements.jsonl    不在なら未加工としてNone
```

loadでは不足ファイルを作らず、不在だけを補完する。破損・権限・版のエラーは通知する。measurementsのNoneは未加工、空listは作成済み0件であり、既存結果をNoneで削除しない。

保存はファイル単位である。Sessionと再読した値を比較し、変更対象だけ保存する。旧版設定の最新版上書きは拒否し、旧フォルダから別の作業用フォルダへの移行機能はこの例に含めない。比較対象はBaseModelとlistであり、配列やDataFrameを追加する場合は項目に合う要素比較が必要である。

| 読む箇所 | 実装 |
|---|---|
| 入力の作成と確認 | [application_sessions.py](../examples/application_sessions.py) |
| 起動設定と共有参照 | [AppContext](../UseCase/application_context.py) |
| Presetsの組立て・結果反映・編集権 | [UseCase/preparation.py](../UseCase/preparation.py) |
| ファイルとの対応 | [Files](../DataManager/preparation/files.py)、[Session](../DataManager/preparation/session.py) |

[出力見本](../sample_outputs/application_sessions)のCSVはハッシュ列追加前の資料であり、そのまま現在のログインには使えない。現在のデータは上記の実行例で作成する。複数対象を一覧で保持・選択する構成は[一括読込と逐次加工](BATCH_PREPARATION.md)を参照する。
