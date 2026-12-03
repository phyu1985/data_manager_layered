# 工事フォルダの編集と確定後の参照

[examples/project_storage.py](../examples/project_storage.py)は、`examples/debug_test_data`を別の場所へコピーして実行する。元の空ファイル・フォルダは維持する。空の.datの解析は行わず、加工結果と進捗には架空の記録を使う。

## 管理する範囲

```text
サーバ側の共通の親/
├─ application/shared/login_locks/        # 工事をまたいだ利用者IDの排他
├─ A工事データフォルダ/                   # Storageルート
│  ├─ storage.json
│  ├─ config/
│  │  ├─ application_control/             # 工事共通の管理場所
│  │  │  ├─ editors/                     # 作業中の所有者記録
│  │  │  ├─ guards/                      # 操作中の短時間.lock
│  │  │  ├─ finalized.json               # 確定対象の記録
│  │  │  └─ finalization.guard           # 確定操作と保存を同期する固定ファイル
│  │  ├─ info.yaml                       # 例ではfinalizedを記録
│  │  ├─ setting.json
│  │  └─ summary.jsonl                   # 工事全体の集約進捗（例で追加）
│  └─ データグループ1/
│     ├─ データ1/                          # 編集権の単位。一人が001/002を担当
│     │  ├─ 001/result.json
│     │  ├─ 002/result.json
│     │  └─ property/progress.jsonl
│     └─ データ2/                          # 別の人が並行して担当できる
└─ 生データ保管先/A工事/データグループ1/    # 入力専用
   ├─ データ1/{001.dat,002.dat,raw_setting.json,summary.txt}
   └─ データ2/{001.dat,002.dat,003.dat,raw_setting.json,summary.txt}
```

`config`は管理場所を置くフォルダであり、Storageルートは工事全体である。管理場所は `Storage.initialize(project, control_directory="config/application_control")` で一度設定する。以後の端末は既存のstorage.jsonから同じ場所を使う。

アプリの版別フォルダをsharedの基準にしない。全端末・全工事・併用するアプリ版が同じ固定のsharedへ接続する設定が必要である。

## 取得から保存まで

| 操作 | 保持する状態と確認先 |
|---|---|
| ログイン | `hold_login_lock(shared, user_id)`がユーザーID別のOSロックを保持する。別工事でも同じIDは競合する |
| 編集開始 | `Storage.edit(データ1)`がconfig/application_control/editorsへ所有者IDを記録する。データ2は別の記録になる |
| 作業中 | フォルダの所有者記録を保持する。短時間ガードの.lockを作業中ずっと保持する方式ではない |
| 保存 | Repositoryがファイルガードを取得し、`commit_guard=handle.commit_guard`で編集権を再確認して置換する |
| 工事全体の進捗 | `RowsRepository.append()`が同じsummaryファイルを排他し、再読込→追加→置換する。各データの編集権だけで集約を保護したことにはしない |
| 強制引継ぎ | `edit(force=True)`が所有者IDを更新する。以前のhandleを使った保存は拒否される |
| 終了 | 自分の所有者記録だけを削除し、ログインロックも解放する |

親フォルダをeditしても、子フォルダを別にeditする呼出しを自動で禁止するわけではない。全端末が「データ1単位」を同じように使う。保存時に別の出力フォルダも保護する処理はEditHandleへ任せる。

同じファイルの更新が重なる場合は、読込・変更・保存を一つの操作へまとめる。読込のロックを解放してからsaveするだけでは更新を取りこぼす。Object形式の工事設定等も、アプリ側で同じ方針を守る必要がある。

## 確定済み工事の参照

例の `show_archive()`は、管理ファイルのない既存の確定データを模擬する。info.yamlのfinalizedを読取りだけで確認し、`register_path_read_only(archive)`でフォルダの絶対パスを**プロセス内メモリ**へ登録する。

モード判定前のinfo読込だけは、`lock_data_file(mode="rb")`とSerializerを直接使う。まだ参照専用登録していない段階で通常のRepository.loadを使うと、既存storage.jsonを見つけた場合に管理ガードが作られるためである。登録後の通常データはRepositoryへ戻して読む。

- Repositoryの読込は `read_only_input()` でその登録を照合し、データ本体をrbで共有ロックして読む。管理用.lockや診断JSONを作らない。
- 変更前の `guard_path_change()` が同じ登録を照合し、Repository等を通る保存を拒否する。
- Storageの初期化・editや、アプリsharedへのStorageルートの切替は行わない。ログインだけは共通sharedで保持する。
- 登録はプロセス終了まで有効である。OSの権限や他端末には作用しない。「全端末が確定済みとして扱い、以後更新しない」という運用が前提となる。

管理下の工事を確定するときは、書込み可能なうちにinfo等の状態を保存し、`storage.finalize(project)`で既存編集者の保存も拒否する。info.yamlは今回の概念例であり、実アプリの確定情報の項目・判定規則は別途対応付ける。

## .lockの残存と実機での確認

通常の短時間.lockと所有者記録は終了時に片付く。`finalization.guard`は同じOSロック対象を維持するため残す。強制終了・SMB切断等では残存記録があり得るため、存在だけで処理中と判断せず、既存の監視・引継ぎ処理を使う。

この例は一つのプロセス内で二人分の取得順序と権利の同時保持を模擬する。別端末の実SMB接続、Windows/Linuxの共有表記、切断復旧は実環境で確認する必要がある。ログインの利用者IDとEditorInfoのuserは別であり、現状の後者はOS利用者名である。

## 実行

```sh
python -m examples.project_storage
python -m examples.project_storage --output demo_project
```

通常は一時フォルダへコピーして終了時に片付ける。結果を観察したい場合は--outputで短い新規パスを指定する。Windowsの長い一時パスではファイル名長の制限に掛かる場合がある。既存フォルダへは出力しない。
