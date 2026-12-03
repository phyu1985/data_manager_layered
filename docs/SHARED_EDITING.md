# Storageクラス

`Storage` は、共有フォルダを使うアプリ同士で **「誰が編集中か」「ファイルを読む・書く順番」「どのフォルダが確定済みか」** を管理する。

## 1. どこに何を置くか

```text
D:/analysis-data/
├── storage.json                  保存領域のIDと管理フォルダの場所
├── application_control/
│   ├── editors/                  フォルダごとの編集中の利用者・端末など
│   ├── guards/                   ファイルの読み書きや保存直前の照合に使う .lock
│   ├── finalized.json            確定したフォルダの一覧
│   └── finalization.guard        書込みと確定・解除を同時に進めないためのファイル
└── run01/                        解析データ
```

`storage.root` は保存ルート、`storage.control_directory` は管理フォルダを返す。管理フォルダを変える場合は、初回の `initialize()` に `control_directory="settings/application_control"` のような相対パスを渡す。

## 2. 保存領域を開く

上の構成で `D:/analysis-data/run01` を渡す場合を例にする。

| API | 動き |
| --- | --- |
| `Storage(root)` | 指定フォルダの直下に `storage.json` が必要。上の例では `D:/analysis-data` を渡す。 |
| `Storage.find(path)` | 指定先から親へ探す。`run01` からは `D:/analysis-data` が見つかる。どこにもなければ `None`。 |
| `Storage.discover(path)` | `find()` と同じ方法で探す。どこにもなければ設定エラーにする。 |
| `Storage.select(path)` | 指定先か親に設定があれば再利用する。どこにもなければ、指定先を初期化する。 |
| `Storage.initialize(root)` | 指定先に保存領域を作る。指定先が設定済みなら再利用し、親の保存領域の中に新規作成しようとするとエラーにする。 |

## 3. 閲覧・編集・確定

| やりたいこと | 使う入口 | 管理フォルダ内で起きること |
| --- | --- | --- |
| 保存済みの解析結果を読む | `AnalysisWorkspace.load()` | Repositoryが各ファイルを読む間、`guards/file-*.lock` を保持する。編集可能なフォルダでは、一式を読み終えるまで所有者JSONも作る。 |
| 編集を始める | `AnalysisWorkspace.edit()` または `storage.edit(directory)` | `guards/editor-*.lock` を取って `editors/<対象のID>.json` を作る。登録後は `.lock` を解放し、編集中は所有者JSONを残す。 |
| 保存する | `save_settings()` など | `file-*.lock` を取って保存を進め、置き換える直前に `commit_guard()` が `editor-*.lock` を取る。保存後は両方を解放する。 |
| 編集を終える | 編集の `with` を抜ける | `editor-*.lock` を取り直し、同じ編集者の登録が残っていれば自分の所有者JSONを削除する。 |
| 確定する・解除する | `storage.finalize(directory)` / `storage.unfinalize(directory)` | 管理フォルダ直下の `finalization.guard` をロックし、`finalized.json` に指定フォルダの相対パスを追加・削除する。処理後はOSロックを解放し、両ファイルは残る。 |

`file-*.lock` と `editor-*.lock` は `guards/` に置かれ、通常は解放時に対応する診断JSONとともに消える。たとえば `D:/analysis-data/run01` を確定すると、既定の構成では `D:/analysis-data/application_control/finalized.json` に `"run01"` が加わる。その結果、`run01` と配下への更新が拒否される。親や子を個別に確定した記録は、`run01` だけを解除しても残る。

Repositoryを自分で組み立てるときは `commit_guard=handle.commit_guard` を渡す。保存直前に所有者JSONを照合し、別端末に引継ぎ済みなら保存を拒否する。

## 4. ファイル操作と状態表示に使うAPI

| API | 使う場面と動き |
| --- | --- |
| `file_guard(path, timeout=...)` | Repositoryを使わず `Path.read_bytes()` などで読む場合に使う。対象の `.lock` を取ってから処理し、使用中なら指定時間だけ待ち、時間内に取れなければ例外になる。読込みは `read_only=True` を渡す。Repositoryは読み書きの際に自動で取得する。 |
| `write_guard(path)` | `Path.write_text()` や `Path.unlink()` を直接使う前に入る。確定済みや参照用の入力への変更を拒否し、書込みが始まった後は `finalize()`・`unfinalize()` を待たせる。フォルダごと削除・移動するときは `include_descendants=True` で配下も調べる。 |
| `read_files_guard(directory)` | 同じフォルダの複数ファイルを一式で読む。たとえば `settings.yaml` と `measurements.jsonl` を続けて読む間に、別端末の編集で内容が切り替わるのを防ぐ。`AnalysisWorkspace.load()` が使う。編集可能なら読む間だけ編集権を取り、確定済みなら読む間は確定解除を待たせる。 |
| `finalized_ancestor(path)` | 対象から親へたどり、最初に確定済みのフォルダを返す。たとえば工事全体とグループ1の両方が確定済みなら、グループ1内のファイルに対してはグループ1を返す。該当なしは `None`。 |
| `editor_info(directory)` | 指定フォルダの所有者JSONから作業者・端末・開始時刻などを読む。読み終えるまで、同じ所有者を登録・変更する処理を待たせる。 |
| `observe_folder(directory)` | ダッシュボード用。`directory` に効いている確定元のパス（自分自身または親）と、`directory` 自身の所有者JSONを返す。該当しない項目は `None`。管理用の `.lock` は作らない。 |

これらの操作は、同じStorageの手順で読み書きするアプリ同士で効く。エクスプローラー等での直接操作にはOS側のアクセス権が適用される。

## 5. 保守

| API | 何を変更するか |
| --- | --- |
| `cleanup_guards()` | 管理フォルダの `guards/` 直下で、OSロックを取得できた `file-00.lock`〜`file-31.lock`、`editor-00.lock`〜`editor-31.lock` を削除する。対になる診断JSONも削除を試みる。使用中のロックや `editors/` の作業者情報は残る。 |
| `cleanup_finalization_guard()` | 全端末のアプリを止めてから、管理フォルダ直下の `finalization.guard` を削除する。確定一覧は `finalized.json` に残り、次の保存などでガードが作り直される。 |
| `Storage.upgrade(root)` | 全端末のアプリを止めてから、旧版の `storage.json` の `protocol` を1から2へ変え、旧版のガードを削除する。解析データと保存領域IDは保持する。作業者情報や使用中のガードがあれば中止する。 |

保守コマンドは `python -m View.storage --help` で確認できる。

## 実行例

- [StorageのAPIとガードを試す](../examples/storage_locks.py) · `python -m examples.storage_locks --gui`
- [別端末への強制引継ぎを試す](../examples/shared_editing.py) · `python -m examples.shared_editing`
- [確定状況と作業者を見る](../View/storage_dashboard.py) · `python -m View.storage_dashboard`
