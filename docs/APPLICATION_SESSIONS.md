# AppContext・Session・Filesの模擬例

設定・作業状態・入出力担当を混ぜず、画面間で何を引き継ぐかを確認する例です。
既存の加工・解析処理と設定の版変換を利用します。既存のmain.pyとAnalysisWorkspaceは変更していません。
ここでのログインは架空の利用者を選ぶ処理で、認証・ロールによる権限判定は含みません。

```powershell
python -m examples.application_sessions
```

引数なしは一時フォルダを使い、終了時に片付けます。ファイルを残して確認する場合は、新規の出力先を指定します。

```powershell
python -m examples.application_sessions outputs/application-sessions
```

## 何を、どこで保持するか

| 部品 | 保持するもの | 寿命 |
|---|---|---|
| [AppContext](../UseCase/application_context.py) | 起動設定、ログイン結果、前準備Sessionへの参照 | アプリの起動中 |
| [ApplicationSettings](../DataManager/application_settings.py) | 共通フォルダのパス、新規設定の初期値 | 起動中。パスは設定JSONを基準に解決 |
| [LoginUseCase](../UseCase/login.py) | 選択用の利用者一覧 | ログイン操作中 |
| LoginSession | 確定したUserModel | ログアウトまで |
| [PreparationSession](../DataManager/preparation/session.py) | 設定・入力行・加工結果・維持項目 | 前準備から加工・解析の作業完了まで |
| [PreparationEditor](../UseCase/preparation.py) | 作業対象のSessionへの参照、既存のEditSession | 画面をまたぐ編集期間 |
| [AccountFiles](../DataManager/accounts.py) / [PreparationFiles](../DataManager/preparation/files.py) | パス・Repositoryの構成 | 必要な読込・保存操作の間だけ |
| ProcessingPresets / AnalysisPresets | 一回の加工・解析に必要な値 | 処理の実行中 |

AppContextにFilesやRepositoryを追加しません。別UseCaseで利用者一覧が必要なら、同じ設定からAccountFilesを作って再読します。
LoginSessionはアプリの選択状態なのでUseCase、PreparationSessionはファイル一式の編集データなのでDataManagerです。
DomainへはSessionを渡さず、必要な値をPresetsへ集めて渡します。

## 呼び出しの流れ

```mermaid
flowchart TD
    Config[application.json] --> Context[AppContext / 設定を保持]
    Context --> Login[LoginUseCase]
    Account[AccountFiles / user.csvを読む] --> Login
    Login --> Identity[LoginSessionを登録]
    Identity --> Open[PreparationEditor.open / 編集権を取得]
    Open --> Read[PreparationFiles.load]
    Read --> Session[PreparationSessionをAppContextへ登録]
    Session --> Build[UseCase / 必要なPresetsを生成]
    Build --> Calculate[Domain / 加工・解析]
    Calculate --> Apply[UseCase / Sessionへ結果反映]
    Apply --> Save[都度生成するPreparationFiles / 再読・比較・保存]
    Save --> Next[次の画面でも同じSessionを利用]
    Next --> Build
    Next --> Finish[作業終了・中止 / 編集権を解放しSessionをNoneへ]
```

[View/session_flow.py](../View/session_flow.py)が同期の模擬画面です。
ログイン→前準備→加工→解析→同条件の再解析を順に呼びます。
加工・解析中はUseCaseがPresetsを作り、処理に成功した内容だけをSessionへ反映します。
測定行はSessionと独立したモデルにするため、Presetsの途中の変更が保存対象へ漏れません。

```mermaid
classDiagram
    AppContext --> ApplicationSettings
    AppContext --> LoginSession
    AppContext --> PreparationSession
    PreparationEditor --> PreparationSession : 同じ参照
    PreparationEditor --> EditSession : 編集期間だけ保持
    PreparationEditor ..> PreparationFiles : 操作ごとに生成
    PreparationFiles ..> PreparationSession : load / save
    PreparationFiles --> Repository : 形式と版変換を委譲
    PreparationSession --> Settings
    PreparationSession --> RawReading
    PreparationSession --> Measurement
```

## 不足ファイルと保存の規則

模擬例の配置は、app設定・アカウント情報・作業フォルダに分けています。

```text
application-sessions/
├─ application.json
├─ accounts/user.csv
├─ datasets/sample01/
│  ├─ readings.csv          必須。この例では加工前入力の作業用コピー
│  ├─ settings.yaml         不在なら設定の初期値をメモリ上で補完
│  └─ measurements.jsonl    不在なら未加工としてNoneを保持
├─ storage.json            共通管理場所の識別情報
└─ application_control/    既存の共有編集管理
```

既存の保存領域配下で実行する場合は、その親の共通管理場所を利用します。
初期状態ではsettingsとmeasurementsはありません。loadはファイルを作りません。
設定の初期値はコピーするので、Sessionを編集してもApplicationSettingsへ戻りません。
ファイルが破損・読取不能・未対応の版の場合はエラーを伝え、不在として補完しません。
measurementsのNoneは未作成、空listは作成済み0件です。既存結果をNoneで暗黙に削除しません。

保存ではSessionの保存対象をファイル別のモデルへ揃え、ファイルを再読して比較します。
SessionやFilesに比較用の基準値を保持しません。この例の比較対象はBaseModelと行のlistです。
NumPy配列・DataFrameを追加する場合は、対応する要素比較をFilesへ明示します。未作成の補完済み設定は初回保存、既存は変更分だけ保存します。
版変換済みの設定には維持項目も含めて比較します。旧版設定は復元できますが、変更を加えて同じ旧版ファイルへ保存する操作は拒否します。
この例は現在版の作業用フォルダを対象とし、旧版フォルダから別フォルダへの移行処理は追加していません。

画面に表示される保存結果の例は次のとおりです。

```text
加工後の保存: ('settings.yaml', 'measurements.jsonl')
変更なしで再保存: ()
解析後の保存: ('settings.yaml', 'measurements.jsonl')
同条件で再解析後の保存: ()
```

## 編集権の寿命と残る前提

PreparationEditor.openのwithは、一画面ではなく一つの編集作業全体を囲みます。
既存Storageを使い、強制引継ぎされた古い編集者の保存は拒否します。
Filesは作り直しても、この編集権が変わらないので、比較と保存へ他の通常編集者は割り込みません。
各ファイルの置換直前にもcommit_guardで権利を確認します。

実GUIでは、既存の画面管理側がcontextlib.ExitStackなどでこのコンテキストを保持し、
作業完了・取消・ウィンドウ終了時に閉じます。画面切替ごとには閉じません。
AppContextは編集権の管理場所にしません。模擬Viewはwithを抜ける際にpreparationだけをNoneへ戻し、loginは残します。
この同期例は例外でも作業終了とします。実GUIで保存失敗後も編集を続ける場合は、画面側で例外を扱い、編集コンテキストを閉じずに再試行します。

保存は従来どおりファイル単位です。複数ファイルの途中で失敗した場合、保存済みのファイルは巻き戻しません。
再試行では再読・比較し直して残る差分を保存できます。SMB・複数端末の実機確認は別途必要です。
Sessionは同期で編集する例で、画面の未保存値と外部の手修正をマージする機能はありません。
利用者IDは模擬例では苗字のローマ字ですが、同姓は重複エラーです。名前変更時のID移行はこの例に含めていません。

主要コードはFilesとSessionを[DataManager/preparation](../DataManager/preparation)へ、組立てと反映を[UseCase/preparation.py](../UseCase/preparation.py)へまとめています。
利用者一覧と設定を含む[出力見本](../sample_outputs/application_sessions)はデータファイルだけを収録し、端末固有の共有管理情報は含めていません。
