# Form Manager

BaseModelの編集値に、候補の絞り込み・表示順・依存項目の再評価を加える仕組みである。画面部品やファイル保存は扱わない。

## ファイルと役割

```text
form_manager/
    form_model.py      # 編集値、入力反映、画面用DTO
    rules_config.py    # ルール設定のBaseModel群
    rules_engine.py    # 候補の評価と依存先の更新
    model_fields.py    # パス・Enum・型制約の共有規則（内部用）
    loader.py          # YAML/JSONの設定読込と初期値適用
    example.py         # モデル組立てと起動（通常はGUI、--consoleで表示例）
    gui_example.py     # PySide6の入力画面とモデル状態の表示
    config/            # ルールと初期値のサンプル
```

読む順は `example.py` の `create_form()` → `FormModel` の公開操作である。候補設定を変えるときは `rules_config.py` と `config/forms.rules.yaml`、評価方法を変えるときは `rules_engine.py` を読む。

`model_fields.py` は3つの処理側が同じパス・型変換を使うための内部実装である。この部分だけを共有し、FormModelとRulesEngineの実行時の相互importを避ける。単純な読書きのラッパーは置かない。

## BaseModel同士の関係

**編集データとルール設定は別系統である。** ルール用のBaseModelが編集値のコピーを持つわけではない。

| クラス | 保持するもの・役割 |
|---|---|
| `FormModel` | 利用側が定義した編集値。画面から使う6つの操作を提供する |
| `RuleModel` | ルール設定だけの共通基底。未定義キーを拒否する設定を共有する |
| `RulesConfig` | 以下3種類のルールをまとめた設定一式 |
| `FilterRule` | 候補を絞り込む条件。`RulesConfig.filters` の各要素 |
| `OrderingRule` | 候補の表示順。`RulesConfig.ordering` の各要素 |
| `StaticChoicesRule` | 候補一覧の供給条件。`RulesConfig.static_choices` の各要素 |
| `RulesEngine` | 設定のコピー・索引・依存グラフ。実行状態を検証するBaseModel。編集モデルへの参照は保存しない |

```mermaid
classDiagram
    direction LR
    BaseModel <|-- FormModel
    BaseModel <|-- RulesEngine
    BaseModel <|-- RuleModel
    RuleModel <|-- RulesConfig
    RuleModel <|-- FilterRule
    RuleModel <|-- OrderingRule
    RuleModel <|-- StaticChoicesRule
    RulesConfig "1" *-- "0..*" FilterRule : filters
    RulesConfig "1" *-- "0..*" OrderingRule : ordering
    RulesConfig "1" *-- "0..*" StaticChoicesRule : static_choices
    FormModel --> RulesEngine : 評価と依存更新を委譲
    RulesEngine --> RulesConfig : 設定のコピーを保持
```

三角矢印は継承、菱形は子要素として保持する関係である。`RulesConfig`は各種ルールの親クラスではなく、リストを持つ集約モデルである。`RuleModel`の継承は設定の検証方針を共有するために限る。

実行例の `AppForm` はFormModelを継承し、`Address` / `Profile` という通常のBaseModelを子として持つ。子は実際の編集値であり、ルール設定型ではない。`OtherSettings` はFormModelを継承せず初期値適用だけを使う例である。

FormModelの公開操作は、接続の `attach_rules`、取得の `form_value` / `form_choices` / `form_dto`、入力の `form_set` / `form_update` である。独自の内部メソッドは持たず、依存先の更新をRulesEngineへ委譲する。

既存の `from form_manager.form_model import RulesConfig, RulesEngine` も維持する。定義元は分かれているが、同じクラスを参照するため、利用側で移行用クラスを使い分ける必要はない。

## 利用の流れ

```python
from form_manager.form_model import FormModel
from form_manager.loader import apply_defaults, load_rules_and_defaults

# formは利用側で定義したFormModelサブクラスのインスタンスである。
engine, defaults = load_rules_and_defaults(
    root_model=form,
    rules_path=rules_path,
    defaults_path=defaults_path,
)
form.attach_rules(engine)
apply_defaults(root_model=form, defaults=defaults)

form.form_update({"address.continent": "america", "address.country": "us"})
dto = form.form_dto()
```

- **新規作成・リセット**：初期値を読み、必要な候補を注入し、接続後に `apply_defaults()` を呼ぶ。注入例は `create_form()` にある。
- **保存済みデータの編集**：復元したモデルへルールを接続する。`defaults_path=None` で初期値を読み込まず利用できる。
- **通常のBaseModelへの初期値適用**：`load_defaults()` → `apply_defaults()` を使う。FormModelへの継承は不要である。

`load_defaults()` と `load_rules_and_defaults()` は値を書き換えない。前者は型変換できることを確認し、ファイルの値をそのまま返す。後者もエンジンの接続・初期値の適用までは行わない。

## Sessionと共有する場合

SessionとFormModelに同じ子モデルのインスタンスを持たせ、編集値の正本を一つにする。組立て時に `form.settings is session.settings` を確認する。Pydanticの再検証設定や独自validatorでコピーを作る場合は、この共有が崩れるためである。

- `form_set()` / `form_update()` は子モデルのフィールドを更新する。依存ルールによるクリアも共有先へ反映される。
- `form_value()` は内部値を返す。EnumはEnumメンバーのままである。
- `form_dto()` は表示用コード・ラベル・候補・入力可否を返し、編集値は変更しない。
- `model_dump()` に評価エンジンは含まれない。保存はFiles等の入出力側が担当する。
- フィールドへの直接代入では依存項目が再評価されない。画面入力にはフォームの公開操作を使う。

### 設定を交換するときの方針

**通常の編集と、設定インスタンス一式の交換を区別する。** `session.settings = Settings(...)` だけでは、フォームは以前のインスタンスを参照し続ける。weakrefでも代入先への自動追従は実現できないため、ここでは使わない。

設定の再読込・新規作成では、**Sessionの更新とフォームの再構成をUseCaseの一操作にまとめる。** Viewはその結果を受け、画面への接続も同じイベントハンドラー内で更新する。UseCaseからViewへは依存させない。

以下はアプリケーション側の概念例である。`Settings` / `SettingsForm` / `create_settings_form` / `_bind_form` は、アプリ側で用意する型・処理であり、form_managerが提供するAPIではない。

```python
# UseCase側：設定の交換はこの操作へ集約する。
def replace_settings(self, settings: Settings) -> SettingsForm:
    # ルール・外部候補も接続し、構築に失敗した場合は現在のSessionを交換しない。
    form = create_settings_form(settings)
    assert form.settings is settings

    self._session.settings = settings
    self._form = form
    return form


# View側の「設定を開く」ハンドラー内：交換と表示更新を一続きに扱う。
form = self._use_case.replace_settings(loaded_settings)
self._bind_form(form)
```

`create_settings_form()` は渡された設定を保持してルールを接続する。保存済み設定へ初期値を無条件適用しない。`_bind_form()` は表示を更新し、古いフォームを捕捉したコールバック等があれば接続し直す。UseCaseの `self._form` だけを交換して終わらせない。

この方針はアプリケーション側の接続管理であり、現在のFormModelに自動追従機能があるという意味ではない。Session全体を一律に読み取り専用化する仕組みは追加せず、まずはインスタンスを交換する経路をこの操作へ集約する。

## 候補と更新の規則

| 対象 | 規則 |
|---|---|
| 候補の供給元 | `static_choices` → `ui_choices_<項目名>()` → Enumの順で選ぶ。静的ルールが条件不一致でも他の供給元へ戻らない |
| `static_choices` | 最後に一致した定義を採用する。一致しなければ空候補となる |
| `when` | フィールド間はAND、同一フィールドの条件リスト内はORである |
| `allow` / `exclude` | 片方だけを指定する。`intersect` は直前の結果、`replace` は供給元の候補から再評価する |
| 表示順 | 指定された候補を先に並べ、未指定部分は元の順序を保つ |
| Enumの表示 | 外部コードをvalue、`.label` プロパティを表示名に使う。labelがなければコードを表示する |
| DTO | `choices=None` は自由入力、`choices=[]` は選択不可である |
| 複数入力 | 辞書の挿入順ではなく、親から子への依存順で反映する |
| 変更後のEnum | 依存先で候補外になった既存値をNoneへクリアする |
| 非Enumの静的候補 | 候補が残る間は既存値を保持し、空候補になればクリアする。新規入力は候補内に限る |

`inject_static_choices_many()` は `(when, choices)` の組を受け取る。`replace=True` で対象の定義を置換する。候補コードや循環の検証に失敗した場合、追加前の定義を保つ。静的候補の自己条件はグラフに含めず、候補取得時に評価する。

`RulesEngine`もBaseModelである。`RulesConfig`は外部設定、エンジンの索引・グラフは実行状態として区別する。`model_validate()` / `model_dump()`が利用でき、`_root`はPrivateAttrのため出力されない。外部設定だけを保存するときは `engine.rules.model_dump()` を使う。従来の位置引数による生成も維持している。`model_validate()`は項目型の検証であり、実際のモデルのパス・候補コード・循環を確認して構成する通常の入口は引き続き `build()` である。

## 前提と制約

- パスは `address.country` の形式である。インスタンス化済みの子BaseModelをたどる。リスト内のモデルや、Noneの子モデルの自動展開は扱わない。
- 初期値はクラス名のブロックから選ぶ。`defaults_model_key` で名前を指定できる。全キーが対象パスに一致する場合だけ、従来のフラット形式も認める。
- 自動クリアする項目はNoneを許容する必要がある。frozenモデルの編集は対象外である。
- 更新は逐次反映であり、途中失敗時の全体ロールバックは行わない。フィールド型を検証するが、モデル全体のバリデータを再実行する仕組みではない。
- 非Enumの静的候補では、保持した既存値が候補外となる場合がある。保存前に適用する業務上の検証は利用側で行う。

## 実行・確認

プロジェクト直下から実行する。

```sh
python -m form_manager.example
python -m form_manager.example --console
python -m unittest discover -s form_manager -p "test_*.py" -v
```

通常実行ではPySide6画面が開く。左で大陸・国・部署等を編集し、右で同じモデルのJSON表示を確認する。大陸をamericaにすると国が米国のみに、europe→フランスでは部署が選択不可になる。「初期値へ戻す」はメモも含め、同じモデルへ起動時の値を適用する。ファイル保存は行わない。

GUIにはPySide6が必要である。`python -m pip install -r form_manager/requirements-gui.txt` でサンプルの依存を追加できる。コンソール例とフォーム本体にはPySide6は不要である。

`form_manager` 内での `python example.py` / `python example.py --console` / `python -m unittest -v` も利用できる。コアの外部依存は `requirements.txt` にある。

Python 3.12.14 / 3.13.3で既存6テストと実行例を確認している。整理前後の候補・更新・初期値読込など52件の状態比較と、公開操作の引数とモデル項目の照合も行っている。
