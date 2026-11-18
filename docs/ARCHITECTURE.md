# 構成と責務

変更理由ごとに担当を分けます。ファイル形式を替えても計算を変えず、計算を替えても保存規則を重ね直さない構成です。

| レイヤ | 担当 | 依存先 |
|---|---|---|
| View | 引数・画面操作・表示 | UseCase |
| UseCase | 入力の組立て、計算、反映、保存の順序 | DataManager / Domain |
| Domain | 業務モデルと入力を変更しない計算 | 外部I/Oに依存しない |
| DataManager | 文法、版互換、パス、ロック、保存、帳票描画 | Domain |

```mermaid
flowchart LR
    View --> UseCase
    UseCase --> Domain
    UseCase --> Files
    Files --> VersionedRepository
    VersionedRepository --> Repository
    Repository --> Serializer
    VersionedRepository --> Converter[VersionConverter / codec]
```

## 主な部品

| 部品 | 決めること |
|---|---|
| ModelBinding | BaseModel / dictの辞書化と復元先の型 |
| Serializer | テキスト・バイト列の文法と専用options |
| Repository | 拡張子、パス、排他、原子的保存 |
| VersionConverter | 実際に通る隣接版のupcast / downcast |
| codec | 現在の型付きモデルとcast用辞書の対応 |
| Files | フォルダ内の配置、Repositoryの構成、保存対象 |
| Presets | 一回の加工・解析に必要な入力 |
| Session | Filesから組み立て、作業中に保持する編集値 |

dictモードのModelBindingは外側だけをコピーします。子モデル・list・配列の分離は処理入力を組み立てる場所で明示します。

## 現行の二つの流れ

| 入口 | 状態の保持と保存 |
|---|---|
| main.py | AnalysisWorkspaceが編集権を管理。AnalysisFilesがSettingsとMeasurementをAnalysisDocument / Presetsへ対応付ける |
| examples.application_sessions | AppContextが設定とSessionを保持。PreparationEditorが編集権、PreparationFilesが再読比較・差分保存を担当 |

Session例は既存mainを置き換えず、画面間の受け渡しを検討するために追加したものです。
どちらもDomainの計算結果をUseCaseが明示的に反映します。Filesへ解析アルゴリズム、AppContextへRepositoryやFilesを集めません。

保存はファイル単位です。複数ファイルや外部DBを含む一括トランザクションはありません。
[全工程](WORKFLOW.md)・[Session](APPLICATION_SESSIONS.md)・[拡張方針](EXTENDING.md)へ進んでください。
