# 一覧から対象を選んで逐次加工する

サンプルUseCaseは[BatchPreparationUseCase](../UseCase/batch_preparation.py)である。Filesは一つ、Sessionは対象フォルダごとに一つ保持し、選択・進捗はUseCaseで管理する。

## まず画面で基本の流れを確認する

```powershell
python -m View.batch_preparation
```

[専用画面](../View/batch_preparation.py)は正常な二対象だけを使い、失敗・設定変更・グループ管理の再現を含めない。

1. 「1. 一覧を読む」で二対象をSessionへ読む。まだ加工・保存は行わない。
2. 加工する対象のチェックを選び、「2. 対象を決める」を押す。
3. 「3. 次の一件を加工して保存」を押す。一押しで一対象だけ進み、入力値・加工後の値・保存したファイルが表へ反映される。
4. 最後に「1」で保存済みの値を再読できる。未選択の対象には結果ファイルを作らない。

一つのFilesと既存BatchPreparationUseCaseを使い、Viewは選択と結果表示だけを担当する。加工は入力から先頭値を引く処理であり、この例の倍率は1である。保存対象はmeasurements.jsonlだけとなる。小さな人工データを同期処理する学習用の例であり、大量データ向けのワーカーや並列実行は含めない。

引数なしでは一時領域を使い、画面終了後に片付ける。結果を残す場合は `python -m View.batch_preparation outputs/batch-basic` のように、既存の保存領域外の新規フォルダを指定する。失敗・スキップ・外部更新の再確認は、前述のコンソール例で別に確認する。

## コンソール例の処理順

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

画面は一対象の返却結果で進捗を更新し、次のprocessへ進める。UseCaseはGUIフレームワークと並列処理に依存しない。長い処理を実画面へ組み込む場合は、ワーカー等への接続を利用側で行う。

## FilesとSessionの寿命

PreparationFiles(root)をUseCaseの生成時に一度作り、load(target, default_settings=...)へ対象を渡す。Filesの内部にある基準フォルダを対象ごとに書き換えない。既存の一対象用load(default_settings=...)も維持している。

保存は同じFilesのsave(session, commit_guard=handle.commit_guard)を呼ぶ。読取Repositoryは共用し、変更ファイルの書込時だけ今回の編集権付きRepositoryを構成する。FilesやSession一覧を作り直す処理ではない。構築時にcommit_guardを固定する従来方式との併用は拒否する。

一覧のSessionは読取スナップショットである。表示後に別端末が更新できるため、実処理時は対象だけの編集権を取得して再読する。条件が変わっていればskippedとし、加工しない。

Presetsへ必要な値を集め、計算成功後に独立した編集用Sessionへ反映する。保存成功後に、その値で一覧を更新する。保存失敗時の未保存編集は一覧へ戻さない。ただしファイル単位の保存なので、途中失敗後の実ファイルは再読して確認する。

この方式は、一覧のSessionへ未保存の手編集をためない前提である。複数対象を画面で手編集して保持する場合は、その対象の編集権と未保存状態を別途管理する必要がある。

## 実行する

```powershell
python -m examples.batch_preparation outputs/batch-preparation
```

[実行例](../examples/batch_preparation.py)は未作成の保存先に四対象を用意する。

| 対象 | 確認する動作 |
|---|---|
| ready | 加工してmeasurements.jsonlだけ保存 |
| invalid | 倍率0による加工失敗。次の対象へ進める |
| changed | 一括読込後に別操作で対象外へ変更。再読で検出しスキップ |
| excluded | 初めから選択しない |

処理後は同じUseCaseで再び一括読込し、保存された結果を確認する。未処理・失敗・対象外のフォルダへ加工結果を作らないことと、各対象の編集権が解放されることも確認する。


## データグループとinfo・進捗

グループ全体を一人が扱う場合は[DataGroupUseCase](../UseCase/data_group.py)を入口にする。通常のBatchPreparationUseCaseは対象ごと、グループから渡された場合は同じ編集権を全対象で使う。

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

settings.datasets_directoryへグループ内のdataを指定する。openのyieldまでにグループの編集権を取得し、呼出元のwith終了時に解放する。各対象の処理は権利を借りるため、一対象が終わっても解放しない。

処理順は、**進捗開始 → 加工・解析とデータ保存 → 保存済みデータの再読 → info反映 → 進捗完了**である。進捗開始を記録できなければ、データ処理を開始しない。

| 結果 | 扱い |
|---|---|
| データ保存・info反映とも成功 | status=processed、info_updated=True |
| データ保存後にinfo反映失敗 | status=processed、info_updated=False。進捗へinfo_pendingを記録 |
| 加工・解析失敗 | status=failed、reasonに理由。既存infoは変更しない |
| 完了時の進捗保存失敗 | management_errorで通知。既に保存したデータ・infoは巻き戻さない |

画面の更新ボタンからgroup.refresh_info(directory)を呼ぶと、再加工せず保存済みデータを反映できる。info_pendingだった進捗だけを完了へ戻し、加工失敗を成功へ書き換えない。進捗ファイル自体が壊れている・保存できない場合は、その原因を直して確認が必要である。

[ManagementFiles](../DataManager/management_files.py)は一対象の集約値だけを置き換え、他対象と管理者メモを保持する。infoの対象別集約値は再生成でき、管理者メモは保持する。進捗は対象ごとの最新試行である。キーはdataからの相対パスで、移動後も同一対象として扱う実運用では安定したIDへ置き換える。既存ExternalUpdaterはWorkspace専用なので、この例ではManagementFilesを直接接続している。DB反映も同じ保存後の位置へ追加できる。

**全クライアントが同じグループのopenを入口にする前提である。** Storage.edit自体には親子フォルダの自動的な競合判定を追加していない。旧来の一対象用Editorでグループ配下へ直接入る運用は混在させない。保存時のcommit_guardはグループの権利を確認し、現実装では書込先の子フォルダの権利も短時間取得する。

実行例：[examples/data_group.py](../examples/data_group.py)。同一グループの二重編集拒否、別グループの同時利用、infoの反映失敗と再更新、解析後の反映を確認する。

```powershell
python -m examples.data_group outputs/data-group
```

ファイル保存は一ファイル単位である。グループの編集権は複数ファイルのトランザクションではなく、強制終了後に進捗がrunningのまま残ることもある。実SMB・Linux接続は別途確認が必要である。
