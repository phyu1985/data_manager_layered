""" 現在の単一モデルと、Objectの版変換に渡す辞書を相互変換する。
"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel

from DataManager.model_conversion import ModelBinding

ObjectModel = TypeVar("ObjectModel", bound=BaseModel)


class ObjectModelCodec(Generic[ObjectModel]):
    """ モデルの検証・辞書化を担当し、版キーを業務フィールドの定義に合わせる。
    """

    def __init__(self,
        *,
        model: type[ObjectModel],
        version_field: str,
        current_version: int,
    ):
        self._binding = ModelBinding(model)
        self._model = model
        self._version_field = version_field
        self._current_version = current_version

    def decode(self,
        value: dict[str, Any],
    ) -> ObjectModel:
        """ upcast後の辞書から現在モデルを生成する。
        """
        # 版をフィールドに持たないモデルへは、管理用の版キーを渡さない。
        data = dict(value)
        if self._version_field not in self._model.model_fields:
            data.pop(self._version_field, None)
        return self._binding.restore_value(data)

    def encode(self,
        value: ObjectModel,
    ) -> dict[str, Any]:
        """ モデルをフィールド名の辞書へ戻し、現在版を記録する。
        """
        return {**self._binding.to_dict(value, by_alias=False), self._version_field: self._current_version}
