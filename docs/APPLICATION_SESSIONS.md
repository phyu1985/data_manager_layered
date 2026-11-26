# AppContext・Session・Files

ユーザーIDとパスワードでログインし、前準備・加工・解析・差分保存を、同期の模擬画面で確認します。ログイン時に取得したユーザー別の共有ロックを、作業終了まで保持します。役割は利用者情報として引き継ぎます。役割ごとの操作制限は各画面で実装する項目です。

```powershell
python -m examples.application_sessions
python -m examples.application_sessions outputs/session-run
```

引数なしは一時フォルダで実行・削除します。保存結果を残す場合は未作成の出力先を指定します。実行例は誤ったパスワード、同一IDの二重ログイン、別IDの同時ログイン、ログアウトや例外終了後の再ログインを確認します。

## ユーザー管理とログイン

```powershell
python -m View.password_hash
python -m View.session_flow
python -m View.session_flow application.json datasets/sample01 yamada
```

`View.session_flow` を引数なしで起動すると、架空の利用者と測定値でログインから解析まで実行し、一時出力を片付けます。

管理者は最初のコマンドで、新規または再設定するパスワードを非表示で2回入力します。表示された1行を `accounts/user.csv` の `password_hash` 列に貼り付けます。Argon2idの文字列にソルトも含まれます。列は `user_id,name,role,password_hash` です。既存の一覧では列の追加と対象者のハッシュ設定が済むまで、その利用者のログインを拒否します。

共有上でCSV全体を暗号化している場合は、[既存の外部エディタでの編集手順](ENCRYPTION.md)でハッシュを貼り付けます。ログインのコマンドには `--encrypted-accounts` を付けます。CSVの復号パスワードと、各利用者のログインパスワードを別々に入力します。

すべての端末で同じ共有の `accounts_directory` を指定します。利用者には `user.csv` の読み取りを許可し、更新は管理者に限定します。管理者が `accounts/login_locks/` を事前作成する場合、そのフォルダではアプリの利用者がロックファイルを作成・開けるように設定します。ロックファイルは解放後も固定名で残るので、運用中は削除・置換を避けます。二重ログインはファイルの有無ではなく、OSの排他ロックを取れるかで判定します。

実際のSMB共有では、別端末からの同時取得、プロセス強制終了、回線断後の再取得を確認してください。共有との接続が切れた場合は作業を閉じ、接続が戻ってから再ログインします。

## PySide6でログインと作業を続ける例

```powershell
python -m pip install -r requirements-gui.txt
python -m View.session_flow_gui
```

1. 架空の利用者 `yamada` でログインし、前準備画面で「別の窓口で同じIDのログインを試す」を押します。独立した `LoginUseCase` が同じ利用者のロック取得を試し、`LoginConflictError` が表示されます。
2. 「前準備を開始」から加工・解析の子画面を開きます。子画面で加工・解析して保存でき、同じIDのログインは引き続き拒否されます。
3. 子画面を閉じ、前準備の作業を終了してから再試行します。編集権は返していますが、ログインは継続中なので再試行は拒否されます。
4. 「ログアウト」して再試行すると成功します。画面に表示される固定名の `.lock` は残り、同じファイルのOSロックを取り直せます。

親ウィンドウがログイン用と作業用の `ExitStack` を持ちます。スロット内の一時スタックで取得し、成功時に `pop_all()` で終了処理を親へ移します。子画面の `show()` が戻っても両方を保持し、ログアウトとウィンドウ終了では編集権を先に、ログインロックを後に返します。[実行例のコード](../View/session_flow_gui.py)

## PySide6で解析画面を切り替える例

```powershell
python -m pip install -r requirements-gui.txt
python -m View.analysis_session
```

画面で「解析を開始」してから「別の作業窓口から編集を試す」を押すと、同じフォルダの編集権は取得できません。「解析して結果確認へ」で画面を切り替え、必要なら「解析画面へ戻る」から戻れます。その間も別の窓口からの編集は拒否されます。「確認順を保存して完了」または「作業を取り消す」の後にもう一度試すと、編集を開始できます。

ウィンドウが `ExitStack` を持ち、開始時に `AnalysisWorkspace.edit()` を開きます。二つの `QWidget` は、それぞれ一度だけ作ったユースケースと同じ `AppContext` を使います。画面切替は `QStackedWidget` の表示を変え、完了・取消・ウィンドウ終了で編集を閉じます。保存結果を残す場合は `python -m View.analysis_session outputs/gui-session` のように新規フォルダを指定します。[実行例のコード](../View/analysis_session.py)

## 保持するものと寿命

| 部品 | 保持するもの | 寿命 |
|---|---|---|
| AppContext | 起動設定、LoginSession、PreparationSessionへの参照 | 起動中 |
| LoginUseCase.open | 認証とユーザー別のOSロック | ログアウトまで |
| LoginSession | 認証済みのUserModel | ログアウトまで |
| PreparationSession | 作業フォルダ、設定、入力行、加工結果、維持項目 | 作業完了・中止まで |
| PreparationEditor | Sessionへの参照と既存EditSession | 複数画面にまたがる編集期間 |
| AccountFiles / PreparationFiles | パスとRepositoryの構成 | 操作時に生成 |
| 加工・解析Presets | その処理に必要な入力 | 一回の処理中 |

FilesやRepositoryをAppContextへ追加しません。利用者一覧が再び必要なら同じ設定からAccountFilesを作って再読します。
認証後はLoginSessionにユーザーID・表示名・役割を引き継ぎます。PreparationSessionはFilesと対応する編集データなのでDataManagerに置きます。

```mermaid
flowchart LR
    Files[Filesで読込・不足設定を補完] --> Session[AppContextのSession]
    Session --> Build[UseCaseでPresetsを生成]
    Build --> Domain[加工・解析]
    Domain --> Apply[UseCaseでSessionへ反映]
    Apply --> Save[Filesで再読・比較・差分保存]
```

PresetsはSessionと独立した値を持ち、処理に成功した結果だけを戻します。DomainへSessionやファイル名は渡しません。

## ファイルと初期状態

```text
application.json
accounts/user.csv
accounts/login_locks/       ユーザーIDごとのOS排他に使う固定ファイル
datasets/sample01/
    readings.csv          必須の作業用入力
    settings.yaml         不在なら起動設定の初期値をコピー
    measurements.jsonl    不在なら未加工としてNone
```

loadは不足ファイルを作りません。不在だけを補完し、破損・権限・版エラーは通知します。
measurements=Noneは未作成、空listは作成済み0件です。既存結果をNoneで暗黙に削除しません。

保存ではSessionをファイル別のモデルへ対応付け、再読した現在版の値と比較します。基準値のキャッシュは持ちません。
変更なしなら書き直さず、未作成の設定は初回保存します。旧版設定への最新版上書きは拒否します。旧フォルダから別フォルダへの移行機能はこの例に含めていません。
比較対象はBaseModelとlistです。配列・DataFrameを追加するときは、その項目に合う要素比較を明示します。

## 編集権と画面の切替

PreparationEditor.openのwithは一画面でなく作業全体を囲みます。Filesを作り直しても同じ編集権を使い、保存確定時はcommit_guardで再確認します。
実GUIでは画面管理側がExitStackなどで保持し、完了・取消・ウィンドウ終了時に閉じます。
同期の模擬Viewは例外も作業終了として扱い、preparationをNoneへ戻してからログアウトし、loginもNoneに戻します。保存失敗後も編集を続ける実画面では、例外を扱って編集を閉じずに再試行します。

保存はファイル単位です。途中失敗した保存済みファイルは巻き戻さず、再試行で残る差分を再比較します。
利用者IDは架空の苗字ローマ字で、同姓は重複エラーになります。

| 読む順 | 実装 |
|---|---|
| 入力を用意して動かす | [application_sessions.py](../examples/application_sessions.py) |
| 画面間の受け渡し | [View/session_flow.py](../View/session_flow.py)、[AppContext](../UseCase/application_context.py) |
| Presets生成・結果反映・編集権 | [UseCase/preparation.py](../UseCase/preparation.py) |
| 読込・比較・保存 | [Files](../DataManager/preparation/files.py)、[Session](../DataManager/preparation/session.py) |

[出力見本](../sample_outputs/application_sessions)にはハッシュ列を追加する前のCSVを収録しています。現行の実行例ではハッシュ列とログイン用のロックファイルも生成します。解析編集の管理情報は、既存領域の配下なら親の管理場所を利用します。

複数対象を一覧で保持・選択する場合は[一括読込と逐次加工](BATCH_PREPARATION.md)を参照してください。一つのFilesと対象ごとのSessionを組み合わせる別のサンプルです。
