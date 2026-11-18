# AppContext・Session・Files

ユーザー選択→前準備→加工→解析→差分保存を、同期の模擬画面で確認します。
既存mainは変更していません。ログインは利用者選択の例で、実認証・権限判定は含みません。

```powershell
python -m examples.application_sessions
python -m examples.application_sessions outputs/session-run
```

引数なしは一時フォルダで実行・削除します。保存結果を残す場合は未作成の出力先を指定します。

## 保持するものと寿命

| 部品 | 保持するもの | 寿命 |
|---|---|---|
| AppContext | 起動設定、LoginSession、PreparationSessionへの参照 | 起動中 |
| LoginUseCase | 選択候補の一覧 | ログイン操作中 |
| LoginSession | 確定したUserModelだけ | ログアウトまで |
| PreparationSession | 作業フォルダ、設定、入力行、加工結果、維持項目 | 作業完了・中止まで |
| PreparationEditor | Sessionへの参照と既存EditSession | 複数画面にまたがる編集期間 |
| AccountFiles / PreparationFiles | パスとRepositoryの構成 | 操作時に生成 |
| 加工・解析Presets | その処理に必要な入力 | 一回の処理中 |

FilesやRepositoryをAppContextへ追加しません。利用者一覧が再び必要なら同じ設定からAccountFilesを作って再読します。
LoginSessionはアプリの選択状態なのでUseCase、PreparationSessionはFilesと対応する編集データなのでDataManagerに置きます。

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
同期の模擬Viewは例外も作業終了として扱い、preparationをNoneへ戻してloginを残します。保存失敗後も編集を続ける実画面では、例外を扱って編集を閉じずに再試行します。

保存はファイル単位です。途中失敗した保存済みファイルは巻き戻さず、再試行で残る差分を再比較します。
利用者IDは架空の苗字ローマ字で、同姓は重複エラーになります。

| 読む順 | 実装 |
|---|---|
| 入力を用意して動かす | [application_sessions.py](../examples/application_sessions.py) |
| 画面間の受け渡し | [View/session_flow.py](../View/session_flow.py)、[AppContext](../UseCase/application_context.py) |
| Presets生成・結果反映・編集権 | [UseCase/preparation.py](../UseCase/preparation.py) |
| 読込・比較・保存 | [Files](../DataManager/preparation/files.py)、[Session](../DataManager/preparation/session.py) |

[出力見本](../sample_outputs/application_sessions)は5つのデータファイルのみです。共有管理情報は実行時に生成し、既存領域の配下なら親の管理場所を利用します。
