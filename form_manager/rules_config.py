""" 候補ルールの設定モデル。ここでは設定の構造だけを定め、評価や編集は行わない。

RuleModelは入力ミスを拒否する共通基底である。
RulesConfigはFilterRule・OrderingRule・StaticChoicesRuleをリストで保持する。
編集値を持つFormModelとは別系統であり、RulesEngineがこの設定を使って評価する。
"""
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class RuleModel(BaseModel):
    """ 設定型だけの共通基底。未定義キーを拒否し、編集データの親には使わない。
    """

    model_config = ConfigDict(extra="forbid")


class FilterRule(RuleModel):
    """ RulesConfig.filtersの一要素。対象の既存候補を条件付きで許可・除外する。
    """

    target: str
    when: dict[str, Any] | None = None
    allow: list[Any] | None = None
    exclude: list[Any] | None = None
    combine: Literal["intersect", "replace"] = "intersect"

    @model_validator(mode="after")
    def check_mode(self) -> Self:
        """ 候補を残す指定と除く指定を、同じルールに混在させない。
        """
        if (self.allow is None) == (self.exclude is None):
            raise ValueError("Specify exactly one of allow and exclude")
        return self


class OrderingRule(RuleModel):
    """ RulesConfig.orderingの一要素。先に表示する候補コードの順序を指定する。
    """

    target: str
    order: list[Any]


class StaticChoicesRule(RuleModel):
    """ RulesConfig.static_choicesの一要素。条件に応じて候補一覧そのものを供給する。

    同じ対象では最後に一致した定義を採用する。FilterRuleはこの候補をさらに絞り込む。
    """

    target: str
    choices: list[Any]
    when: dict[str, Any] | None = None


class RulesConfig(RuleModel):
    """ 三種類のルールをまとめ、RulesEngineへ渡す設定一式。

    各ルールを継承するのではなく、用途別のリストで保持する。編集値や実行状態は含めない。
    """

    version: str | None = None
    filters: list[FilterRule] = Field(default_factory=list)
    ordering: list[OrderingRule] = Field(default_factory=list)
    static_choices: list[StaticChoicesRule] = Field(default_factory=list)
