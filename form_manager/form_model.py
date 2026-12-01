""" 編集値と画面向け操作を持つFormModelの入口。

設定の型はrules_config、評価と依存更新はrules_engine、共有する型解釈はmodel_fieldsに置く。
旧来のimportを維持するため、ルール関連の公開クラスもこのモジュールから参照できる。
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any, cast

from pydantic import BaseModel, PrivateAttr

if __package__:
    from form_manager.model_fields import _collect_paths, _enum_class, _resolve_field, _validate_value, _value_code
    from form_manager.rules_config import FilterRule, OrderingRule, RuleModel, RulesConfig, StaticChoicesRule
    from form_manager.rules_engine import RulesEngine
else:
    from model_fields import _collect_paths, _enum_class, _resolve_field, _validate_value, _value_code
    from rules_config import FilterRule, OrderingRule, RuleModel, RulesConfig, StaticChoicesRule
    from rules_engine import RulesEngine

# 定義元は役割別に分けるが、既存の「from form_model import ...」も同じクラスを返す。
__all__ = [
    "FormModel",
    "RulesConfig",
    "FilterRule",
    "OrderingRule",
    "StaticChoicesRule",
    "RuleModel",
    "RulesEngine",
]


class FormModel(BaseModel):
    """ 編集値を持ち、画面へ候補・入力可否を返すフォームの基底モデル。

    子のBaseModelをSessionと共有する場合、入力と依存値のクリアはその実体へ反映する。
    入力・DTOの公開操作をここへ集め、依存先の再評価はRulesEngineへ委譲する。
    エンジンはPrivateAttrで接続し、model_dumpの保存値には含めない。
    """

    _engine: RulesEngine | None = PrivateAttr(default=None)

    def attach_rules(self, engine: RulesEngine):
        """ 対象のフィールド構成を確認し、値を変更せず評価エンジンを接続する。
        """
        if _collect_paths(self) != engine.targets:
            raise ValueError("Engine and model paths differ")
        self._engine = engine

    def form_value(self, path: str) -> Any:
        """ ドットパスが指すモデルの現在値を返す。Enumは内部のメンバーのままとする。
        """
        owner, name = _resolve_field(self, path)
        return getattr(owner, name)

    def form_choices(self, path: str) -> list[dict[str, Any]] | None:
        """ 表示用の候補を返す。Noneは自由入力、空リストは選択不可を表す。
        """
        owner, name = _resolve_field(self, path)
        enum_type = _enum_class(owner, name)
        choices_method = getattr(owner, f"ui_choices_{name}", None)

        # 静的ルール、利用側のui_choices_*、Enumの順に供給元を選ぶ。
        # 静的ルールの条件に一致しなくても、他の供給元へ戻して候補を増やさない。
        items: list[Any]
        if self._engine and self._engine.has_static_rules(path):
            items = self._engine.static_choices_for(root=self, target=path)
            if enum_type is not None:
                items = [_validate_value(self, path, item) for item in items]
        elif callable(choices_method):
            items = list(cast(Iterable[Any], choices_method()))
        elif enum_type is not None:
            items = list(enum_type)
        else:
            return None

        # 供給元の候補を外部コードへ揃え、条件による絞り込みと表示順を適用する。
        codes = [_value_code(item) for item in items]
        filtered = self._engine.filter_codes(root=self, target=path, base_codes=codes) if self._engine else codes

        # 値と表示名を分けて返す。Enumのlabelはプロパティとして取得する。
        result: list[dict[str, Any]] = []
        for code in filtered:
            item = items[codes.index(code)]
            label = getattr(item, "label", None)
            result.append({"value": code, "label": str(label if label is not None else code)})
        return result

    def form_dto(self) -> dict[str, list[dict[str, Any]]]:
        """ 各フィールドの値・候補・入力可否を、画面へ渡す既存形式で返す。
        """
        fields: list[dict[str, Any]] = []
        for path in _collect_paths(self):
            owner, name = _resolve_field(self, path)
            choices = self.form_choices(path)
            if _enum_class(owner, name) is not None:
                kind = "enum"
            else:
                kind = "select" if choices is not None else "text"

            # DTOの生成は参照だけである。表示するたびに値をクリアしたり初期化したりしない。
            fields.append({
                "name": path,
                "value": _value_code(getattr(owner, name)),
                "choices": choices,
                "disabled": choices == [],
                "kind": kind,
            })
        return {"fields": fields}

    def form_set(self, path: str, value: Any):
        """ 一項目の入力を検証して反映し、その変更に依存する項目を再評価する。
        """
        # 型と現在の候補を確認し、この入力自身が不正なら値を書き換えない。
        converted = _validate_value(self, path, value)
        choices = self.form_choices(path)
        if converted is not None and choices is not None:
            if _value_code(converted) not in [choice["value"] for choice in choices]:
                raise ValueError(f"Unavailable choice: {path}: {value!r}")

        # 入力の確定後に依存先を更新する。Noneを許容しない依存先等での失敗は巻き戻さない。
        owner, name = _resolve_field(self, path)
        setattr(owner, name, converted)
        if self._engine is not None:
            self._engine._refresh_dependents(self, path)

    def form_update(self, updates: dict[str, Any]):
        """ 複数項目を親から子の順で更新する。全体を巻き戻す操作ではない。
        """
        paths = _collect_paths(self)
        unknown = set(updates) - set(paths)
        if unknown:
            raise ValueError(f"Unknown paths: {unknown}")

        # 呼出側の辞書順ではなく依存順を使い、親の候補更新後に子の入力を検証する。
        order = self._engine.dependency_order() if self._engine else paths
        for path in order:
            if path in updates:
                self.form_set(path, updates[path])
