# FilesとSessionで作業データを扱う設計

## 目的

複数のファイルから読んだ値を、前準備・加工・解析の画面で引き継ぎ、必要なタイミングで変更分だけ保存する。ファイル名や版の違いを各UseCaseへ散らさず、保存済みの正本はファイル、編集中の値はSessionとして扱う。画面を移ることと、保存することは別の操作にする。

## 誰が何を持ち、どこで保存するか

[`PreparationFiles`](../DataManager/preparation/files.py) は、フォルダ内のファイル名とRepositoryをまとめる。`load()` で複数ファイルの値を [`PreparationSession`](../DataManager/preparation/session.py) へ集め、`save()` ではSessionの各項目を保存先へ対応付ける。ファイルの文法や版変換はRepositoryとSerializerへ任せ、Files自身は読み込んだ一覧や編集値をキャッシュしない。

| 部品 | 持つもの・担当すること |
| --- | --- |
| Files（DataManager） | 保存先とRepositoryの構成。ファイルの不足をどう扱うか、どの項目をどこへ保存するか。 |
| PreparationSession（DataManager） | 作業フォルダ、設定、入力行、加工結果などの編集値。Repositoryや編集権は持たない。 |
| AppContext（UseCase） | 起動設定と、次の画面にも渡すSessionへの参照。画面遷移や保存は実行しない。 |
| EditHandle（DataManager） | `Storage.edit()` で取得した編集権の窓口。`commit_guard()` で保存直前の照合と書き込みを保護する。 |
| PreparationEditor（UseCase） | 今回のSessionと `EditHandle`。ハンドルの `commit_guard` をFiles経由でRepositoryへ渡す。 |
| Presets（Domain） | 一回の加工・解析で使う値。UseCaseがSessionから組み立て、処理結果をSessionへ反映する。 |

Filesはモデル一個ごとではなく、前準備フォルダなど、一緒に扱うファイルのまとまりで作る。現在の前準備では、`settings.yaml`、`readings.csv`、`measurements.jsonl` を一つのFilesで扱う。Sessionもその入出力に対応する編集データなのでDataManagerに置き、DataManagerからUseCaseを参照する構造にはしない。

## 操作すると、何が変わるか

| 操作例 | メモリとファイルの状態 |
| --- | --- |
| 前準備を開始 | 編集権を取得してからFilesが読み、Sessionを返す。`AppContext.preparation` に同じSessionを登録する。読込だけではデータファイルを作らない。 |
| 設定がない対象を開く | 起動設定の初期値をコピーしてSessionへ入れる。必須の `readings.csv` がない場合や、存在するファイルが壊れている場合はエラーにする。 |
| 前準備から加工・解析画面へ移る | 同じSessionを使う。画面の切替だけで保存したり、編集権を返したりしない。 |
| 設定を編集、または加工・解析を実行 | Sessionの値を更新する。加工・解析は独立したPresetsで処理し、成功した結果をUseCaseがSessionへ戻す。この時点ではファイルは変わらない。 |
| 保存する | Filesが現在のファイルを再読してSessionと比較し、違うファイルだけ保存する。成功したファイル名を返し、差分がなければ空のtupleを返す。 |
| 作業を完了・中止する | 編集の終了処理を閉じ、AppContextからSessionの参照を外す。未保存の値は保存されず、既に保存したファイルは元に戻らない。ログインは別に継続できる。 |

`measurements=None` は未加工、空のlistは加工済みの0件を表す。既存の加工結果を `None` にして保存しても、ファイル削除には読み替えずエラーにする。

比較用に「読込時の値」と「編集値」をSessionへ二重に持たせない。保存時に再読した値を基準にする。ただし、再読・比較だけで同時編集を防げるわけではない。編集期間は `Storage.edit()`、保存確定時は `commit_guard` で権利を確認する。保存はファイル単位であり、途中で失敗しても保存済みのファイルまでは巻き戻さない。再試行時に残る差分を読み直す。

旧版の設定も読込時には現在モデルへ揃うが、旧版ファイルへの最新版上書きは認めない。変更した旧版設定を保存しようとすると拒否し、現在版の作業用フォルダへ移すよう通知する。別フォルダへの移行そのものは、この前準備の例には含めていない。

## SessionとPresetsの使い分け

Sessionは「作業を続け、最後に保存するための値」、Presetsは「今回の処理に必要な値」である。Sessionに保存用のSettingsを持たせても、加工・解析へその階層をそのまま渡す必要はない。

[`build_processing_presets()` / `build_analysis_presets()`](../UseCase/preparation.py) が、必要な設定と入力だけを平坦なPresetsへ集める。処理途中でSessionまで変わらないよう参照を切り離し、結果を検証してから `apply_presets()` で保存対象の項目へ反映する。旧版互換の `retained_values` など、計算に使わない値はSessionに残す。

```text
Filesで読込 → Sessionで編集 → UseCaseがPresetsを組立て → Domainで加工・解析
                         ↑                              ↓
                         └──── UseCaseが結果を反映 ─────┘
                         ↓ 保存操作
                    Filesで再読・比較 → 変更したファイルだけ保存
```

加工・解析中にPresetsが中心になるのは、この分担による。DomainはSessionや保存先を知らずに処理でき、ファイルの配置を変えても計算処理を変更せずに済む。

## PySide6の実装例

[`PreparationEditor.open()`](../UseCase/preparation.py) が編集権を取得してSessionを作る。各画面にはAppContext経由でSessionを渡し、編集の終了処理は親ウィンドウの `ExitStack` に預ける。Sessionを `None` にするだけでは編集権は解放されないため、終了処理と参照の片付けを一か所にまとめる。

以下は[親ウィンドウの実装](../View/session_flow_gui.py)から、作業データの寿命に関わる部分を抜き出した例である。二重開始の防止、例外表示、画面更新は省略している。

```python
# 前準備の開始時。Filesが読み込んだSessionを、各画面へ渡す。
with ExitStack() as pending:
    editor = pending.enter_context(
        PreparationEditor.open(self._context.settings, self._directory)
    )
    self._context.preparation = editor.session
    self._editor = editor
    self._work_scope = pending.pop_all()

# 加工・解析して保存するボタン。画面を開く操作とは分けて呼ぶ。
editor = self._editor
session = self._context.preparation
if editor is not None and session is not None:
    process(session)
    summary = analyze(session)
    saved_files = editor.save(session)

# 作業を終える時。先に子画面の操作を止め、編集権と共有参照を片付ける。
self._child.close()
try:
    self._work_scope.close()
finally:
    self._editor = None
    self._context.preparation = None
```

`pop_all()` で終了処理を親へ移すため、ボタン処理や子画面の `show()` が戻っても編集は続く。保存時はEditorが今回のSessionと編集権を確認し、Filesへ委譲する。通常の保存エラーでは、画面側が例外を表示して同じ作業を続け、必要なら再保存できる。作業終了ではログイン用スタックを閉じない。ログインの寿命は[二重ログインを防ぐ設計](LOGIN_SESSION.md)にまとめている。

実行例は `python -m View.session_flow_gui` で起動する。「前準備を開始」から子画面を開き、加工・解析・保存して前準備へ戻る。子画面を閉じただけではSessionと編集権が残り、「前準備の作業を終了」で両方を片付ける。コンソールで再保存時の差分まで確認する場合は `python -m examples.application_sessions` を使う。

## 複数対象を扱う場合

一覧画面では、対象ごとにSessionを持ち、一つのFilesへ対象パスを渡して読む。[`BatchPreparationUseCase`](../UseCase/batch_preparation.py) はこの構成で、一覧のSessionは表示・選択用のスナップショットとして扱う。選んだ対象を処理するときは編集権を確保し、ファイルを再読して選択条件を再確認してから加工・保存する。この一覧は、未保存の手編集を対象切替えの間も保持する用途には使っていない。

Filesを常駐させるか操作時に作るかは、利用範囲に合わせる。単一対象の `PreparationEditor` は読込・保存時にFilesを作り、一括処理は同じFilesを使い回す。どちらもFilesをAppContextへ入れず、共通のパスは起動設定、対象別の編集値はSession、編集権はEditorまたは作業を統括するUseCaseが持つ。[一括読込・選択・保存](BATCH_PREPARATION.md)に、グループ全体で編集権を保つ例もまとめている。
