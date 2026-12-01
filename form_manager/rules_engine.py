""" 設定ルールを評価し、フィールド間の依存に従って候補と既存値を更新する。

RulesConfigは読み込んだ設定、RulesEngineはその設定を実行するオブジェクトである。
FormModelの具体的なサブクラスを知らず、現在値と候補を参照して依存先を再評価する。
"""
from __future__ import annotations

from graphlib import TopologicalSorter
from typing import TYPE_CHECKING, Any, Self

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr

if __package__:
    from form_manager.model_fields import _collect_paths, _enum_class, _resolve_field, _validate_value, _value_code
    from form_manager.rules_config import RulesConfig, StaticChoicesRule
else:
    from model_fields import _collect_paths, _enum_class, _resolve_field, _validate_value, _value_code
    from rules_config import RulesConfig, StaticChoicesRule

# 実行時の相互importを避ける。フォームは値の所有者であり、エンジンを生成・継承しない。
if TYPE_CHECKING:
    if __package__:
        from form_manager.form_model import FormModel
    else:
        from form_model import FormModel


class RulesEngine(BaseModel):
    """ ルールと依存グラフを管理し、候補の評価・変更に伴う依存値のクリアを行う。

    RulesConfigは外部設定、ここで持つ索引と依存グラフは実行状態である。
    編集モデルへの参照はPrivateAttrに置き、model_dumpへ循環参照を持ち込まない。
    パス・候補コード・循環まで確認して構成するときはbuildを使う。
    """

    model_config = ConfigDict(extra="forbid")

    rules: RulesConfig
    targets: list[str]
    ordering_map: dict[str, list[Any]] = Field(default_factory=dict)
    static_map: dict[str, list[StaticChoicesRule]] = Field(default_factory=dict)
    parents_map: dict[str, set[str]] = Field(default_factory=dict)
    children_map: dict[str, set[str]] = Field(default_factory=dict)
    _root: BaseModel | None = PrivateAttr(default=None)

    def __init__(self,
        rules: RulesConfig,
        targets: list[str],
        ordering_map: dict[str, list[Any]] | None = None,
        static_map: dict[str, list[StaticChoicesRule]] | None = None,
        parents_map: dict[str, set[str]] | None = None,
        children_map: dict[str, set[str]] | None = None,
        _root: BaseModel | None = None,
    ):
        """ 従来の位置引数・キーワード引数を保ち、実行状態をBaseModelで検証する。
        """
        super().__init__(
            rules=rules,
            targets=targets,
            ordering_map={} if ordering_map is None else ordering_map,
            static_map={} if static_map is None else static_map,
            parents_map={} if parents_map is None else parents_map,
            children_map={} if children_map is None else children_map,
        )
        self._root = _root

    @classmethod
    def build(cls, root: BaseModel, rules: RulesConfig) -> Self:
        """ モデルとルールを接続し、フィールド・候補コード・循環を検証して返す。
        """
        # 外部設定はコピーし、編集モデルの実体はそのまま参照する。
        engine = cls(rules.model_copy(deep=True), _collect_paths(root), _root=root)
        engine.ordering_map = {rule.target: rule.order for rule in engine.rules.ordering}
        for rule in engine.rules.static_choices:
            engine.static_map.setdefault(rule.target, []).append(rule)

        # ルールの組合せが成立してから呼出側へ渡し、入力のたびに構成検証を繰り返さない。
        engine._rebuild_dependencies()
        return engine

    def parents_of(self, target: str) -> set[str]:
        """ 対象が参照する親を、内部グラフから切り離した集合として返す。
        """
        return set(self.parents_map.get(target, set()))

    def children_of(self, parent: str) -> set[str]:
        """ 親の変更で再評価する直接の子を返す。
        """
        return set(self.children_map.get(parent, set()))

    def dependency_order(self) -> list[str]:
        """ 親の評価が終わってから子を評価する順序を返す。
        """
        return list(TopologicalSorter(self.parents_map).static_order())

    def has_static_rules(self, target: str) -> bool:
        """ 条件の一致にかかわらず、静的候補の定義が存在するかを返す。
        """
        return target in self.static_map

    def inject_static_choices(self,
        *,
        target: str,
        choices: list[Any],
        when: dict[str, Any] | None = None,
        replace: bool = False,
    ):
        """ 候補ルールを一件追加する。replace=Trueなら対象の既存定義を置換する。
        """
        self.inject_static_choices_many(target=target, entries=[(when, choices)], replace=replace)

    def inject_static_choices_many(self,
        *,
        target: str,
        entries: list[tuple[dict[str, Any] | None, list[Any]]],
        replace: bool = False,
    ):
        """ 条件別の候補をまとめて登録し、構成が不正なら追加前の状態へ戻す。
        """
        self._validate_codes(target, [])
        previous = self.static_map.copy()
        rules = [] if replace else list(self.static_map.get(target, []))
        rules.extend(StaticChoicesRule(target=target, when=when, choices=choices) for when, choices in entries)

        # 候補コードと依存関係を一緒に確認する。失敗時は候補だけが残る状態にしない。
        self.static_map[target] = rules
        try:
            self._rebuild_dependencies()
        except Exception:
            self.static_map = previous
            raise

    def inject_ordering(self, *, target: str, order: list[Any]):
        """ 候補の表示順を検証して登録する。指定のない候補の順序は維持する。
        """
        self._validate_codes(target, order)
        self.ordering_map[target] = list(order)

    def static_choices_for(self, *, root: BaseModel, target: str) -> list[Any]:
        """ 最後に一致した静的候補を返し、どれも一致しなければ空リストを返す。
        """
        for rule in reversed(self.static_map.get(target, [])):
            if _matches_conditions(root, rule.when):
                return list(rule.choices)
        return []

    def filter_codes(self, *, root: BaseModel, target: str, base_codes: list[Any]) -> list[Any]:
        """ 対象の候補を定義順に絞り込み、表示順を付けて返す。
        """
        current = list(base_codes)
        for rule in self.rules.filters:
            if rule.target != target or not _matches_conditions(root, rule.when):
                continue

            # replaceは元の候補から、intersectはそれまでの結果から評価する。
            # allowへ書いた値でも、供給元に存在しない候補を追加することはない。
            source = base_codes if rule.combine == "replace" else current
            if rule.allow is not None:
                current = [code for code in source if code in rule.allow]
            else:
                current = [code for code in source if code not in (rule.exclude or [])]

        # 安定ソートにより、順序の未指定部分は元の並びを維持する。
        order = self.ordering_map.get(target, [])
        current.sort(key=lambda code: order.index(code) if code in order else len(order))
        return current

    def _refresh_dependents(self, root: FormModel, path: str):
        """ 変更の影響を受ける子孫だけを、親から子へ評価して不成立の値をクリアする。
        """
        # 直接の子だけでなく、子からさらに影響する項目まで集める。
        descendants: set[str] = set()
        pending = list(self.children_of(path))
        while pending:
            child = pending.pop()
            if child not in descendants:
                descendants.add(child)
                pending.extend(self.children_of(child))

        # 子孫を親から評価する。値を消した親の状態を、その下の項目も参照できるようにする。
        for child in self.dependency_order():
            if child not in descendants:
                continue
            choices = root.form_choices(child)
            if choices is None:
                continue
            owner, name = _resolve_field(root, child)
            current = root.form_value(child)
            if current is None:
                continue

            # Enumは候補外なら消す。非Enumの静的候補は、候補が残る間は既存値を保つ。
            is_static = self.has_static_rules(child) and _enum_class(owner, name) is None
            if is_static:
                invalid = not choices
            else:
                invalid = _value_code(current) not in [choice["value"] for choice in choices]
            if invalid:
                # 子のクリアは直接反映し、このループで子孫を順に処理する。更新処理を再帰発火させない。
                converted = _validate_value(root, child, None)
                setattr(owner, name, converted)

    def _validate_codes(self, path: str, codes: list[Any]):
        """ 登録対象のパスを確認し、Enumなら外部コードの存在も検証する。
        """
        if path not in self.targets:
            raise ValueError(f"Unknown field path: {path}")
        if self._root is None:
            return
        owner, name = _resolve_field(self._root, path)
        enum_type = _enum_class(owner, name)
        if enum_type is not None:
            allowed = [_value_code(member) for member in enum_type]
            for code in codes:
                if code is not None and code not in allowed:
                    raise ValueError(f"Unknown enum code: {path}: {code!r}")

    def _rebuild_dependencies(self):
        """ 設定から依存グラフを作り、すべての検証に成功した場合だけ反映する。
        """
        parents: dict[str, set[str]] = {path: set() for path in self.targets}
        static_rules = [rule for rules in self.static_map.values() for rule in rules]

        # 候補の参照先とwhenの参照元を確認し、子から親への依存を集める。
        for rule in [*self.rules.filters, *static_rules]:
            if isinstance(rule, StaticChoicesRule):
                codes = rule.choices
            else:
                codes = rule.allow if rule.allow is not None else rule.exclude or []
            self._validate_codes(rule.target, codes)
            for path, expected in (rule.when or {}).items():
                self._validate_codes(path, expected if isinstance(expected, list) else [expected])
                # 静的候補の自己条件は、DTO再取得で評価する。グラフには自己ループを作らない。
                if path == rule.target and isinstance(rule, StaticChoicesRule):
                    continue
                parents[rule.target].add(path)
        for path, order in self.ordering_map.items():
            self._validate_codes(path, order)

        # 循環があればここで失敗する。未完成のグラフで既存の状態を上書きしない。
        tuple(TopologicalSorter(parents).static_order())
        children: dict[str, set[str]] = {path: set() for path in self.targets}
        for path, dependencies in parents.items():
            for parent in dependencies:
                children[parent].add(path)
        self.parents_map = parents
        self.children_map = children


def _matches_conditions(root_model: BaseModel, conditions: dict[str, Any] | None) -> bool:
    """ フィールド間はAND、同一フィールドの条件リスト内はORで照合する。
    """
    for path, expected in (conditions or {}).items():
        values = expected if isinstance(expected, list) else [expected]
        owner, name = _resolve_field(root_model, path)
        if _value_code(getattr(owner, name)) not in values:
            return False
    return True
