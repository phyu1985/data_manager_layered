# 保存領域と共有編集

全端末から到達できる共通の保存ルートを一度設定する。各端末はデータの親をたどってルート直下の `storage.json` を見つけ、そこに記録された同じ管理フォルダを使う。

引数なしの `python -m View.storage` は、一時フォルダで保存領域の初期設定を試す。実際の共有先を設定するときはパスを指定する。

```powershell
python -m View.storage D:/analysis-data
python main.py D:/analysis-data/run01
```

初回設定を含めるなら`python main.py D:/analysis-data/run01 --storage-root D:/analysis-data`も使える。PythonからはStorage.selectで選択する。既存領域の配下を指定すると親領域を再利用し、未設定の解析編集はエラーにする。

```text
analysis-data/
├── storage.json
├── application_control/
│   ├── guards/     保存・権利確認の短い区間を保護
│   └── editors/    対象ごとの編集所有者
├── run01/
└── run02/
```

`storage.json` は保存領域の識別情報として、編集やガードの清掃が終わった後も残る。障害調査や実行例で `application_control` の場所を確認するときは、読み取り専用プロパティ `storage.control_directory` を使える。

保存領域IDと相対パスで対象を識別する。ガードはfile用32個・editor用32個の固定枠へ割り当て、数千の解析フォルダを再帰走査しない。同じ枠を使う操作だけが短時間直列化され、別データの編集は並行できる。大小文字だけが違う対象名は避ける。

管理フォルダを別の場所に置く場合は、初期設定時に保存ルートからの相対パスを指定する。

```powershell
python -m View.storage D:/analysis-data/A --control-directory settings/application_control
```

この場合、`A/storage.json` に `"control_directory": "settings/application_control"` が記録される。既存の識別ファイルに項目がなければ、これまでどおりルート直下の `application_control` を使う。設定済みの場所を違うパスで初期化し直すとエラーになる。管理パスを指定した領域は、対応版へ全クライアントを更新してから使う。

## 編集権と一時ロック

| 対象 | 期間・解除 |
|---|---|
| 編集権 | edit開始から終了まで。所有者JSONとセッションIDで判断 |
| OSロック | 権利の変更・照合と保存確定などの短い区間 |
| 一時ガード | 正常終了・通常例外で削除。存在だけで編集中と判断しない |

`Storage.edit()` が返す `EditHandle` はフォルダの編集権を扱う。`force=True` で引継ぎが成立すると、共有側の所有者が切り替わり、古いハンドルからの保存と新しい所有者情報の削除は拒否される。前の画面の未保存データはその画面に残る。PIDや経過時間による自動失効は行わない。複数ファイルの一括トランザクションではない。

所有者はStorage.editor(path)で確認できる。利用者・端末・PID・開始時刻・セッションIDを記録する。強制終了後に残った所有者情報は、確認と明示的な復旧のために維持する。

## 作業結果を確定して参照専用にする

保存領域のルートやデータグループなど、確定したい既存フォルダを指定する。確定したフォルダと配下はアプリから読み込める。編集開始、ファイルの新規作成・上書き・追記、アプリで行う削除・改名は書込みと同じ扱いになる。

```powershell
python -m View.storage D:/analysis-data/A工事 --finalize
python -m View.storage D:/analysis-data/A工事/データグループ1 --finalize
python -m View.storage D:/analysis-data/A工事/データグループ1 --finalized-status
python -m View.storage D:/analysis-data/A工事 --unfinalize
```

GUIでは `python -m examples.storage_locks --gui` を起動し、「確定と参照専用」タブで試せる。ツリーには各フォルダの書込み状態と確定元を表示する。グループ1を確定して配下のデータ1を選ぶと、結果の読み込みは成功し、上書き・新規作成は履歴に拒否理由が出る。続いてA工事を確定し、A工事だけを解除すると、グループ1だけが参照専用に戻る。

Pythonでは `Storage.discover(directory)` で開き、`finalize(directory)`、`unfinalize(directory)`、`finalized_ancestor(path)` を使う。上の例では最後に工事全体を解除しても、グループ1自身の確定は残る。`StorageFinalizedError` に対象パスと確定フォルダが表示される。

状態は管理フォルダの `finalized.json` に保存する。保存と確定の変更は `finalization.guard` で調整するため、確定前に取得したハンドルでも次の保存は拒否される。新規に `Path` などで書込みを行う機能を作る場合は `Storage.write_guard(path)` の中で操作する。フォルダを丸ごと移動・削除する場合は `include_descendants=True` を指定し、移動・改名では移動先も確認する。生のファイル操作を行うツールや、確定を確認する前の旧版アプリにはこの制御は及ばない。共有を利用するアプリをそろえて更新してから確定機能を使う。

全端末のアプリを終了した保守中は、確定用ガードを削除できる。コマンド実行中もアプリの起動を控える。使用中と判定したファイルは残し、その理由を表示する。

```powershell
python -m View.storage "D:/analysis-data/A工事" --cleanup-finalization-guard
```

対象には `storage.json` がある保存ルートを指定する。削除するのは `finalization.guard` だけである。確定情報の `finalized.json` は保持され、次の保存・確定・状態確認でガードが再作成される。

## 工事の作業状況とログインを見る

```powershell
python -m View.storage_dashboard
python -m View.storage_dashboard --storage-root "D:/analysis-data/A工事" --login-lock-directory "D:/application/accounts/login_locks"
```

引数なしでは架空の工事と利用者を表示する。各タブの「保存ルートを選ぶ」「ロック格納フォルダを選ぶ」から実データに切り替えられる。起動時の指定もタブごとに省略できる。ログイン用フォルダの親を指定する場合は `--accounts-directory` を使う。「確定と参照専用」には書込み状態、確定元、作業者、作業ホスト、編集開始時刻が並ぶ。作業者欄はフォルダ自身の所有者記録であり、強制終了後にも残る場合がある。実データを開く場合は、フォルダを展開して配下を確認する。選択行から確定・解除も操作できる。見本の上書き・新規作成は実際に編集権を取得して保存するため、同じフォルダに作業者が登録されていれば拒否される。

「ログイン状況」では共有先にあるログイン用ファイルを再読し、ログイン中・残存ファイル・確認不可を区別する。端末名、PID、取得時刻は診断記録から読める場合に表示する。見本では「見本ユーザーをログアウト」を押すと一覧から行が消える。ダッシュボードの両タブは1分ごとに自動更新される。すぐに確認したい場合は各タブから手動で再読できる。 [ログインの仕組み](LOGIN_SESSION.md)

## 単独Repositoryと前提

保存領域外の読取りは実ファイルの共有ロックを使い、補助ファイルを作らない。保存時だけ対象の隣に一時.lockを置き、解放時に削除する。JSONLの直接追記は実ファイルも排他ロックする。単独Repositoryにはフォルダ全体の編集権はない。

PortalockerのTemporaryFileLockへ、削除・再作成と待機者の競合対策を委譲する。依存はportalocker[win32]>=4.4.2,<5である。共有ルートを含む親階層へ全端末から到達でき、管理情報の作成・更新・削除権限が必要である。ロック不能時にロックなしへ切り替えない。

規約を通らない外部アプリの書込みを遮断する仕組みではない。実SMB・Linux・ネットワーク分断時の競合は別途確認が必要である。

## 調査と旧プロトコル

一時ガードのJSONはacquired_at / user / host / process_id / lock_id / resources / purposeを記録する。取得後だけ更新し、取得失敗した待機者は書き換えない。異常終了時の最後の取得者情報であり、現在もそのプロセスが動いている証拠ではない。Windowsでは排他中に別ハンドルで読めない場合があり、取得者自身はfile_guardの戻り値でLockInfoを参照できる。

管理プロトコルは2である。旧方式の領域は自動更新しない。全クライアントを停止・更新し、所有者情報を確認した後に`python -m View.storage D:/analysis-data --upgrade`で移行する。データと保存領域IDを維持して管理規約だけを更新する。

## 競合の調べ方

取得失敗の例外には、要求した操作、対象、ロック先が表示される。ガードの競合では、取得記録を読める場合に、直近の操作・対象・ユーザー・端末・PID・取得時刻も表示される。別のファイルの名前が出ている場合は、別の対象が同じガード枠を使っている。フォルダ編集の競合では、所有者JSONの場所も表示する。

ガード取得側は、排他中の `.lock` を別ハンドルから読めない環境でも調べられるよう、隣に `*.lock.info.json` を作る。内容は調査用の取得記録で、取得中かどうかはOSの応答で判定する。作成できない場合や取得・解放の直前直後では、相手の記録を表示できないことがある。診断ファイルは解放時に片付け、残存ガードの清掃で取得できた場合も一緒に回収する。

データ本体を置換するときの `PermissionError` には、ガードの取得失敗と区別できるよう保存先とOSの詳細を表示する。外部アプリがファイルを保持している場合、そのアプリのプロセス名はこの例外からは分からない。

## 残存ガードの清掃

main.py / View.end_to_endは開始時と終了時に清掃する。通常例外でも終了時確認を行い、残存対象と理由を表示する。強制終了・電源断では次回の開始時または保守時に確認する。

```powershell
python -m View.storage D:/analysis-data --cleanup
```

既存領域だけを対象にし、新規領域は作らない。upgradeとの併用は不可である。

| API | 用途 |
|---|---|
| Storage.cleanup_guards() | 同じ保存領域の既知ガードを清掃 |
| UseCase.storage.storage_session | 開始・終了時の清掃と結果通知 |
| cleanup_lock_files(paths) | 呼出側が把握する単独ガードだけを指定して清掃 |

対象はguards直下のfile-00〜31.lock / editor-00〜31.lockである。非待機のOSロックとファイル同一性の確認で、使用中や差し替わった対象を保護する。POSIXはロック保持中、Windowsは閉じた後に同一性を確認して削除し、共有制限時は短く再試行する。

未知名・通常ファイル以外・リンクに差し替えられた管理場所は削除しない。storage.json / editorsの所有者情報 / 解析データも対象外である。保存領域IDが変わった場合は停止して報告する。清掃できない場合も取得者JSONを切り詰めない。

LockCleanupReportはremovedとremainingを返し、remainingの各項目はpath / kind / reasonを持つ。kindはbusy（使用中）、error（権限・I/O等）、unsafe（未知名・差替え等）である。CLI終了コードは残存なし0、残存あり1、未設定・引数不正2である。本体処理の成功を清掃未完了だけで失敗扱いにはしない。

共有利用中は別端末が後からガードを作れるため、常時0件は保証しない。所有者の強制引継ぎは清掃とは別の操作である。

`python -m examples.storage_locks` は、空のフォルダから `Storage` の公開APIを直接実行する。[2] は同じ `.lock` の二重取得とデータ本体への直接操作、[3] は編集者の登録と保存確定時のガードを比較する。[4] は強制引継ぎ、[5] は処理中断時の解放、[6] は残存ガードの清掃、[7] は旧規約からの移行、[8] はルートとグループ単位の確定・解除を確認する。出力先を引数で指定すると、管理ファイルやサンプルデータを終了後に見られる。編集中の所有者JSONを手元で確認したいときは `--pause` を指定する。[実行例のコード](../examples/storage_locks.py)

### PySide6でファイルの状態を観察する

```powershell
python -m examples.storage_locks --gui
```

1. **ファイル用ガードを取得**すると、`file-*.lock` が現れる。別の窓口から同じガードを試すと例外が表示され、データ本体への直接追記は成功する。
2. **編集権を取得**すると、`editors` に所有者JSONが現れる。続けて **保存確定ガードを保持** すると、短時間の `editor-*.lock` も現れる。
3. **保存してガードを解放**すると `editor-*.lock` が消え、所有者JSONは編集権を解放するまで残る。

一覧の行を選ぶと、そのファイルのパスと内容を確認できる。排他中の `.lock` を直接開けない場合は、取得側が作成した診断用JSONを表示する。ガードを保持して観察する間はボタンで明示的に区間を延ばしており、通常の保存では書き込みが終わると解放される。閉じると編集権とガードを片付ける。 [実行例の画面](../View/storage_locks_gui.py)

強制引継ぎは `python -m examples.shared_editing` で確認できる。[実行例のコード](../examples/shared_editing.py)

グループ配下を一人でまとめて編集する場合は[グループの処理例](BATCH_PREPARATION.md#データグループとinfo進捗)を参照する。親子フォルダの自動排他ではなく、グループの編集権を全操作へ渡す構成である。
