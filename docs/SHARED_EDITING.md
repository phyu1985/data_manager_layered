# 保存領域と共有編集

全端末から到達できる共通の保存ルートを一度設定します。アプリの配置場所や版ごとに管理場所を変えず、データ側のstorage.jsonから同じapplication_controlを見つけます。

```powershell
python -m View.storage D:/analysis-data
python main.py D:/analysis-data/run01
```

初回設定を含めるなら`python main.py D:/analysis-data/run01 --storage-root D:/analysis-data`も使えます。PythonからはStorage.selectで選択します。既存領域の配下を指定すると親領域を再利用し、未設定の解析編集はエラーにします。

```text
analysis-data/
├── storage.json
├── application_control/
│   ├── guards/     保存・権利確認の短い区間を保護
│   └── editors/    対象ごとの編集所有者
├── run01/
└── run02/
```

`storage.json` は保存領域の識別情報として、編集やガードの清掃が終わった後も残ります。障害調査や実行例で `application_control` の場所を確認するときは、読み取り専用プロパティ `storage.control_directory` を使えます。

保存領域IDと相対パスで対象を識別します。ガードはfile用32個・editor用32個の固定枠へ割り当て、数千の解析フォルダを再帰走査しません。同じ枠を使う操作だけが短時間直列化され、別データの編集は並行できます。大小文字だけが違う対象名は避けます。

## 編集権と一時ロック

| 対象 | 期間・解除 |
|---|---|
| 編集権 | edit開始から終了まで。所有者JSONとセッションIDで判断 |
| OSロック | 権利の変更・照合と保存確定などの短い区間 |
| 一時ガード | 正常終了・通常例外で削除。存在だけで編集中と判断しない |

AnalysisWorkspace.editで編集し、force=Trueで明示的に引き継げます。強制引継ぎは旧プロセスを終了させず、旧セッションの保存と、新所有者情報の削除を拒否します。PIDや経過時間による自動失効は行いません。複数ファイルの一括トランザクションではありません。

所有者はStorage.editor(path)で確認できます。利用者・端末・PID・開始時刻・セッションIDを記録します。強制終了後に残った所有者情報は、確認と明示的な復旧のために維持します。

## 単独Repositoryと前提

保存領域外の読取りは実ファイルの共有ロックを使い、補助ファイルを作りません。保存時だけ対象の隣に一時.lockを置き、解放時に削除します。JSONLの直接追記は実ファイルも排他ロックします。単独Repositoryにはフォルダ全体の編集権はありません。

PortalockerのTemporaryFileLockへ、削除・再作成と待機者の競合対策を委譲します。依存はportalocker[win32]>=4.4.2,<5です。共有ルートを含む親階層へ全端末から到達でき、管理情報の作成・更新・削除権限が必要です。ロック不能時にロックなしへ切り替えません。

規約を通らない外部アプリの書込みを遮断する仕組みではありません。実SMB・Linux・ネットワーク分断時の競合は別途確認が必要です。

## 調査と旧プロトコル

一時ガードのJSONはacquired_at / user / host / process_id / lock_id / resources / purposeを記録します。取得後だけ更新し、取得失敗した待機者は書き換えません。異常終了時の最後の取得者情報であり、現在もそのプロセスが動いている証拠ではありません。Windowsでは排他中に別ハンドルで読めない場合があり、取得者自身はfile_guardの戻り値でLockInfoを参照できます。

管理プロトコルは2です。旧方式の領域は自動更新しません。全クライアントを停止・更新し、所有者情報を確認した後に`python -m View.storage D:/analysis-data --upgrade`で移行します。データと保存領域IDを維持して管理規約だけを更新します。

## 残存ガードの清掃

main.py / View.end_to_endは開始時と終了時に清掃します。通常例外でも終了時確認を行い、残存対象と理由を表示します。強制終了・電源断では次回の開始時または保守時に確認します。

```powershell
python -m View.storage D:/analysis-data --cleanup
```

既存領域だけを対象にし、新規領域は作りません。upgradeとの併用は不可です。

| API | 用途 |
|---|---|
| Storage.cleanup_guards() | 同じ保存領域の既知ガードを清掃 |
| UseCase.storage.storage_session | 開始・終了時の清掃と結果通知 |
| cleanup_lock_files(paths) | 呼出側が把握する単独ガードだけを指定して清掃 |

対象はguards直下のfile-00〜31.lock / editor-00〜31.lockです。非待機のOSロックとファイル同一性の確認で、使用中や差し替わった対象を保護します。POSIXはロック保持中、Windowsは閉じた後に同一性を確認して削除し、共有制限時は短く再試行します。

未知名・通常ファイル以外・リンクに差し替えられた管理場所は削除しません。storage.json / editorsの所有者情報 / 解析データも対象外です。保存領域IDが変わった場合は停止して報告します。清掃できない場合も取得者JSONを切り詰めません。

LockCleanupReportはremovedとremainingを返し、remainingの各項目はpath / kind / reasonを持ちます。kindはbusy（使用中）、error（権限・I/O等）、unsafe（未知名・差替え等）です。CLI終了コードは残存なし0、残存あり1、未設定・引数不正2です。本体処理の成功を清掃未完了だけで失敗扱いにはしません。

共有利用中は別端末が後からガードを作れるため、常時0件は保証しません。所有者の強制引継ぎは清掃とは別の操作です。

`python -m examples.storage_locks` は、空のフォルダから `Storage` の公開APIを直接実行します。[2] は同じ `.lock` の二重取得とデータ本体への直接操作、[3] は編集者の登録と保存確定時のガードを比較します。[4] は強制引継ぎ、[5] は処理中断時の解放、[6] は残存ガードの清掃、[7] は旧規約からの移行を確認します。出力先を引数で指定すると、管理ファイルやサンプルデータを終了後に見られます。[実行例のコード](../examples/storage_locks.py)

強制引継ぎは `python -m examples.shared_editing` で確認できます。[実行例のコード](../examples/shared_editing.py)

グループ配下を一人でまとめて編集する場合は[グループの処理例](BATCH_PREPARATION.md#データグループとinfo進捗)を参照してください。親子フォルダの自動排他ではなく、グループの編集権を全操作へ渡す構成です。
