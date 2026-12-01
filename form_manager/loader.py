""" 外部ルールと初期値を読み、呼出側が適用するための値を返す。

loadは編集モデルを書き換えない。初回作成・明示的なリセット時だけapply_defaultsを呼ぶ。
公開する三つの関数を先に置き、ファイル読込の細部は末尾へまとめる。
"""
import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, TypeAdapter
from ruamel.yaml import YAML

# 定義元から読み込み、設定・編集モデル・実行エンジンの役割を区別する。
if __package__:
    from form_manager.form_model import FormModel
    from form_manager.model_fields import _collect_paths, _resolve_field, _validate_value
    from form_manager.rules_config import RulesConfig
    from form_manager.rules_engine import RulesEngine
else:
    from form_model import FormModel
    from model_fields import _collect_paths, _resolve_field, _validate_value
    from rules_config import RulesConfig
    from rules_engine import RulesEngine


def load_defaults(
    *,
    root_model: BaseModel,
    defaults_path: str | Path,
    defaults_model_key: str | None = None,
) -> dict[str, Any]:
    """ モデル別の初期値を選び、パスと型を確認する。モデルへの適用は行わない。
    """
    raw = TypeAdapter(dict[str, Any]).validate_python(_load_yaml_or_json(defaults_path))
    key = defaults_model_key or type(root_model).__name__
    paths = _collect_paths(root_model)

    # 明示名またはクラス名のブロックを選ぶ。従来のフラット形式は全キーが対象パスなら認める。
    # 別モデルの初期値を、ブロックが一つという理由だけで流用しない。
    if key in raw and isinstance(raw[key], dict):
        block = raw[key]
    elif defaults_model_key is None and set(raw).issubset(paths):
        block = raw
    else:
        raise ValueError(f"Defaults block not found: {key}")

    # 読込段階では型変換できることだけを確認し、ファイルに書かれた値のまま返す。
    # 実際の型変換と候補制限はapply_defaultsで、現在のフォームへ適用するときに行う。
    defaults = TypeAdapter(dict[str, Any]).validate_python(block)
    for path, value in defaults.items():
        if path not in paths:
            raise ValueError(f"Unknown default path: {path}")
        _validate_value(root_model, path, value)
    return defaults


def load_rules_and_defaults(
    *,
    root_model: FormModel,
    rules_path: str | Path,
    defaults_path: str | Path | None = None,
    defaults_model_key: str | None = None,
) -> tuple[RulesEngine, dict[str, Any]]:
    """ ルールを評価用に構成し、指定があれば初期値も返す。接続・適用は呼出側で行う。
    """
    # 保存可能なルール設定から、現在モデルのパスを検証した評価エンジンを作る。
    rules = RulesConfig.model_validate(_load_yaml_or_json(rules_path))
    engine = RulesEngine.build(root_model, rules)

    # 保存済みデータを開く場合はNoneを渡し、ルールだけを利用できるようにする。
    defaults: dict[str, Any] = {}
    if defaults_path is not None:
        defaults = load_defaults(
            root_model=root_model,
            defaults_path=defaults_path,
            defaults_model_key=defaults_model_key,
        )
    return engine, defaults


def apply_defaults(*, root_model: BaseModel, defaults: dict[str, Any]):
    """ 初期値を既存モデルへ適用する。フォームでは依存順と候補制限にも従う。
    """
    # 型の不正は書込み前に検出する。モデル全体を作り直さず、共有している実体へ反映する。
    converted = {path: _validate_value(root_model, path, value) for path, value in defaults.items()}
    if isinstance(root_model, FormModel):
        # form_updateと同じ逐次更新であり、途中の候補エラーに対する全体巻戻しは行わない。
        root_model.form_update(converted)
    else:
        for path, value in converted.items():
            owner, name = _resolve_field(root_model, path)
            setattr(owner, name, value)


def _load_yaml_or_json(path: str | Path) -> Any:
    """ 拡張子でJSONとYAMLを選ぶ。内容の構造は公開ローダー側で検証する。
    """
    path = Path(path)
    with path.open(encoding="utf-8") as stream:
        if path.suffix.lower() == ".json":
            return json.load(stream)
        return YAML(typ="safe").load(stream)
