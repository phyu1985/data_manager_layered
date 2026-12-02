# 二重ログインを防ぐ設計

## 目的

共有フォルダを使うアプリで、同じユーザーIDを複数の端末から同時に使うことを防ぐ。どの端末でも同じIDには同じロックを使い、画面を移動したり作業を終えたりしても、ログアウトまではそのロックを保持する。

## どこにファイルができ、何が二重ログインを止めるか

すべての端末が同じ共有の `accounts_directory` を使う。[`hold_login_lock()`](../DataManager/login_locks.py) は、その直下に `login_locks/` がなければ作成する。ファイル名はユーザーIDのSHA-256から決まり、`portalocker.TemporaryFileLock` がファイルを開く際に、存在しなければ作成する。そのファイルにOSの排他ロックを取れた端末だけがログインを続けられる。

| 操作例 | ファイルとログインの状態 |
| --- | --- |
| 端末Aで `yamada` が初めてログイン | `accounts_directory/login_locks/<yamadaのSHA-256>.lock` が作られ、AがOSのロックを取得する。 |
| Aが前準備画面から子画面へ移動 | Aは同じロックを保持し続ける。 |
| 端末Bで同じ `yamada` のログインを試す | Bは同じファイルを開くが、Aがロックを保持しているため、待たずに拒否される（`LoginConflictError`）。別のIDであれば別のファイルを使う。 |
| Aがログアウトし、Bが再試行する | AはOSロックを解放し、ファイルを片付ける。Bは同じ名前のファイルでログインできる。 |

Windowsでは、Aがファイルを閉じた直後にBが先に開くことがある。この場合はAが削除を見送り、Bがログアウトするときに片付ける。強制終了などでファイルが残った場合も、次のログインで再利用できる。共有先を利用するアプリは、すべて同じ方式に更新してから使う。

## ログイン状況の確認

ログインに成功した処理が、アプリのユーザーID、端末名、PID、取得時刻を `.lock` と診断用の `.lock.info.json` に書く。診断JSONはOSロックの解放前に片付ける。端末の強制終了で記録が残ることがある。

`python -m View.storage_dashboard` の「ログイン状況」では、既存ファイルのロックを短時間試し、「ログイン中」「残存ファイル」「確認不可」に分けて表示する。旧方式のファイルや診断が読めない状態では、ユーザーIDや端末が分からないことがある。

## PySide6の実装例

[`LoginUseCase.open()`](../UseCase/login.py) が `hold_login_lock()` を使い、コンテキストが開いている間だけロックを保持する。[`AppContext.login`](../UseCase/application_context.py) は各画面に渡す利用者情報であり、終了処理は親ウィンドウの `ExitStack` が持つ。PySide6の `show()` はすぐに戻るため、画面を開くボタン処理が終わっても、終了処理を親ウィンドウに預けておく必要がある。

以下は[親ウィンドウの実装](../View/session_flow_gui.py)から、ロックの寿命に関わる部分を抜き出した例である。

```python
# ログイン時。self._login は LoginUseCase である。
with ExitStack() as pending:
    session = pending.enter_context(self._login.open(user_id, password))
    self._context.login = session

    # 終了処理を親へ移す。pending は空になり、with を抜けてもロックは残る。
    self._login_scope = pending.pop_all()

# ログアウト時、または親ウィンドウの終了時。
try:
    self._release_work()  # 開いている作業を閉じ、編集権を返す。
finally:
    try:
        self._login_scope.close()  # open() を抜けてOSロックを解放する。
    finally:
        self._context.login = None
```

`enter_context()` はログインを開き、その終了処理を登録する。`pop_all()` より前に失敗すれば、一時スタックが取得済みのロックを解放する。作業だけを終える場合は `_release_work()` までであり、ログイン用スタックは閉じない。

実行例は `python -m View.session_flow_gui` で起動する。「別の窓口で同じIDのログインを試す」で、保持中の拒否とログアウト後の成功を確認できる。
