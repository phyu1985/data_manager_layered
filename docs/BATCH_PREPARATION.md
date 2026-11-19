# 一覧から対象を選んで逐次加工する

サンプルUseCaseは[BatchPreparationUseCase](../UseCase/batch_preparation.py)です。Filesは一つ、Sessionは対象フォルダごとに一つ保持し、選択・進捗はUseCaseで管理します。

```mermaid
flowchart TD
    Load[一つのFilesで一括読込] --> Sessions[パスをキーにSession一覧を保持]
    Sessions --> Select[読み込んだ属性で選択]
    Select --> Edit[一対象の編集権を取得]
    Edit --> Reload[その対象だけ再読・条件を再確認]
    Reload -->|対象外へ変化| Skip[スキップ]
    Reload -->|対象| Presets[加工用Presetsを組立て]
    Presets --> Process[加工・結果を編集用Sessionへ反映]
    Process --> Save[Filesで差分保存]
    Save --> Result[一覧のSessionと進捗を更新]
    Result --> Next[編集権を解放して次の対象へ]
```

## 呼ぶ順序

```python
batch = BatchPreparationUseCase(settings)
batch.load(directories)
batch.select(lambda session: session.measurements is None and session.settings.generate_output)

for directory in batch.selected:
    result = batch.process(directory)
```

| 操作・値 | 役割 |
|---|---|
| load(directories) | 一括読込。dict[Path, PreparationSession]として内部保持 |
| sessions | 一覧表示で参照するSessionのtuple。加工前の属性を見られる |
| select(where) | 属性で対象を選び、選択順と再確認用の条件を保持 |
| selected | 処理待ちのパス一覧。画面のチェック状態も条件へ組み込める |
| process(directory) | 一対象を再読・加工・保存し、結果を返す |
| results | processed / skipped / failedと、保存ファイル名・理由 |

画面は一対象の返却結果で進捗を更新し、次のprocessへ進めます。実GUIでは処理をワーカー等へ接続してください。このサンプルにGUIフレームワークや並列処理は含めていません。

## FilesとSessionの寿命

PreparationFiles(root)をUseCaseの生成時に一度作り、load(target, default_settings=...)へ対象を渡します。Filesの内部にある基準フォルダを対象ごとに書き換えません。既存の一対象用load(default_settings=...)も維持しています。

保存は同じFilesのsave(session, commit_guard=editing.commit_guard)を呼びます。読取Repositoryは共用し、変更ファイルの書込時だけ今回の編集権付きRepositoryを構成します。FilesやSession一覧を作り直す処理ではありません。構築時にcommit_guardを固定する従来方式との併用は拒否します。

一覧のSessionは読取スナップショットです。表示後に別端末が更新できるため、実処理時は対象だけの編集権を取得して再読します。条件が変わっていればskippedとし、加工しません。

Presetsへ必要な値を集め、計算成功後に独立した編集用Sessionへ反映します。保存成功後に、その値で一覧を更新します。保存失敗時の未保存編集は一覧へ戻しません。ただしファイル単位の保存なので、途中失敗後の実ファイルは再読して確認してください。

この方式は、一覧のSessionへ未保存の手編集をためない前提です。複数対象を画面で手編集して保持する場合は、その対象の編集権と未保存状態を別途管理する必要があります。

## 実行する

```powershell
python -m examples.batch_preparation outputs/batch-preparation
```

[実行例](../examples/batch_preparation.py)は未作成の保存先に四対象を用意します。

| 対象 | 確認する動作 |
|---|---|
| ready | 加工してmeasurements.jsonlだけ保存 |
| invalid | 倍率0による加工失敗。次の対象へ進める |
| changed | 一括読込後に別操作で対象外へ変更。再読で検出しスキップ |
| excluded | 初めから選択しない |

処理後は同じUseCaseで再び一括読込し、保存された結果を確認します。未処理・失敗・対象外のフォルダへ加工結果を作らないことと、各対象の編集権が解放されることも確認します。
