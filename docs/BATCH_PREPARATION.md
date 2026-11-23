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


## データグループとinfo・進捗

グループ全体を一人が扱う場合は[DataGroupUseCase](../UseCase/data_group.py)を入口にします。通常のBatchPreparationUseCaseは対象ごと、グループから渡された場合は同じ編集権を全対象で使います。

```text
共有保存先/
├── storage.json / application_control/
├── group01/
│   ├── management/
│   │   ├── info.json
│   │   └── progress.json
│   └── data/
│       ├── sample01/  設定・入力・加工結果
│       └── sample02/  設定・入力・加工結果
└── group02/
```

```python
with DataGroupUseCase.open(group_directory, settings) as group:
    group.load(directories)
    group.select(lambda session: session.measurements is None)
    for directory in group.selected:
        result = group.process(directory)

    group.select(lambda session: session.measurements is not None)
    for directory in group.selected:
        result = group.analyze(directory)
```

settings.datasets_directoryへグループ内のdataを指定します。openのyieldまでにグループの編集権を取得し、呼出元のwith終了時に解放します。各対象の処理は権利を借りるため、一対象が終わっても解放しません。

処理順は、**進捗開始 → 加工・解析とデータ保存 → 保存済みデータの再読 → info反映 → 進捗完了**です。進捗開始を記録できなければ、データ処理を開始しません。

| 結果 | 扱い |
|---|---|
| データ保存・info反映とも成功 | status=processed、info_updated=True |
| データ保存後にinfo反映失敗 | status=processed、info_updated=False。進捗へinfo_pendingを記録 |
| 加工・解析失敗 | status=failed、reasonに理由。既存infoは変更しない |
| 完了時の進捗保存失敗 | management_errorで通知。既に保存したデータ・infoは巻き戻さない |

画面の更新ボタンからgroup.refresh_info(directory)を呼ぶと、再加工せず保存済みデータを反映できます。info_pendingだった進捗だけを完了へ戻し、加工失敗を成功へ書き換えません。進捗ファイル自体が壊れている・保存できない場合は、その原因を直して確認が必要です。

[ManagementFiles](../DataManager/management_files.py)は一対象の集約値だけを置き換え、他対象と管理者メモを保持します。infoの対象別集約値は再生成でき、管理者メモは保持します。進捗は対象ごとの最新試行です。キーはdataからの相対パスで、移動後も同一対象として扱う実運用では安定したIDへ置き換えます。既存ExternalUpdaterはWorkspace専用なので、この例ではManagementFilesを直接接続しています。DB反映も同じ保存後の位置へ追加できます。

**全クライアントが同じグループのopenを入口にする前提です。** Storage.edit自体には親子フォルダの自動的な競合判定を追加していません。旧来の一対象用Editorでグループ配下へ直接入る運用は混在させません。保存時のcommit_guardはグループの権利を確認し、現実装では書込先の子フォルダの権利も短時間取得します。

実行例：[examples/data_group.py](../examples/data_group.py)。同一グループの二重編集拒否、別グループの同時利用、infoの反映失敗と再更新、解析後の反映を確認します。

```powershell
python -m examples.data_group outputs/data-group
```

ファイル保存は一ファイル単位です。グループの編集権は複数ファイルのトランザクションではなく、強制終了後に進捗がrunningのまま残ることもあります。実SMB・Linux接続と実GUIは別途確認が必要です。
