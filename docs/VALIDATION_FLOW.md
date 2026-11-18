# 検証する場所

設定・入力・業務上の意味を一つのvalidateへ集めません。情報が揃った段階で一度確認し、形式固有の条件はその形式に閉じます。

| 段階 | 確認する内容 | 担当 |
|---|---|---|
| 構成時 | 区切り、ヘッダ宣言、矛盾する設定 | Optionsの生成処理 |
| Serializer構成時 | 対応するモデルモード・形式 | Serializer |
| 読込時 | 列数、キー、引用、件数、終端 | Serializer |
| モデル復元時 | 型、必須項目、モデルの制約 | ModelBinding / Pydantic |
| 版変換時 | 版の判別、登録経路、版番号の整合 | VersionedRepository / VersionConverter |
| 保存前 | 出力形式で表現できる値・キー | Serializer / codec |
| 保存確定時 | 上書き指定、現在の編集権 | Repository / commit_guard |
| 加工・解析前 | 処理に必要な意味上の条件 | UseCase / Domain |

CSVの項目宣言と件数指定は別の設定へ分け、使わない方式の値まで並べません。名前付き生成メソッドで方式を確定し、読取ループで設定の組合せを再検証しない構成です。

不在を許容するかはFilesが決めます。壊れた入力・権限不足・不明版を「ファイルなし」として新規値へ置き換えません。差分保存はモデルへ正規化した値を比較しますが、計算結果の妥当性は別途業務側で確認します。

実装の入口：[csv_options.py](../DataManager/serializers/csv_options.py)、[model_conversion.py](../DataManager/model_conversion.py)、[versioning.py](../DataManager/versioning.py)。検証結果は[VALIDATION](../VALIDATION.md)を参照してください。
