""" 波形のメタと配列を、一つの現在文書として受け渡す。
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any, Generic, TypeVar, cast

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, SerializeAsAny

from DataManager.errors import SerializationError
from DataManager.model_conversion import ModelBinding
from DataManager.serializers.arrays import ArrayValue

# 未パラメータ化の文書でも、dictを汎用BaseModelとして辞書化しない順序にする。
MetadataValue = TypeVar("MetadataValue", bound=dict[str, Any] | BaseModel)


class WaveformDocument(BaseModel, Generic[MetadataValue]):
    """ 型付きメタと配列。旧形式で維持する値は解析入力と分けて持つ。
    """

    # 配列は現在の所有権を保つ。NumPyをJSONへ変える責務はここへ持ち込まない。
    model_config = ConfigDict(arbitrary_types_allowed=True, extra="forbid")

    # 未パラメータ化で生成しても、Metaサブクラスの項目を辞書化時に落とさない。
    metadata: SerializeAsAny[MetadataValue]
    data: ArrayValue
    retained_values: dict[str, Any] = Field(default_factory=dict[str, Any])


class WaveformModelCodec(Generic[MetadataValue]):
    """ 現在メタを検証し、配列をJSON化せず版変換の辞書へ受け渡す。
    """

    def __init__(self,
        *,
        metadata_model: type[MetadataValue],
        version_field: str,
        current_version: int,
    ):
        self._metadata = ModelBinding(metadata_model)
        self._version_field = version_field
        self._current_version = current_version

    def decode(self,
        value: dict[str, Any],
    ) -> WaveformDocument[MetadataValue]:
        """ cast済みのメタと配列を、現在文書へ復元する。
        """
        array = value.get("data")
        metadata = value.get("metadata")
        retained = value.get("retained_values", {})
        if not isinstance(array, np.ndarray) or not isinstance(metadata, dict) or not isinstance(retained, dict):
            raise SerializationError("波形文書にはmetadataのdict、dataの配列、retained_valuesのdictが必要です")

        # メタだけをモデルで復元し、主配列は複製・JSON化せず現在文書へ引き継ぐ。
        return WaveformDocument(
            metadata=self._metadata.restore_value(cast(dict[str, Any], metadata)),
            data=cast(ArrayValue, array),
            retained_values=dict(cast(dict[str, Any], retained)),
        )

    def encode(self,
        value: WaveformDocument[MetadataValue],
    ) -> dict[str, Any]:
        """ メタだけを辞書化し、配列は型と値を保ってcastへ渡す。
        """
        if not isinstance(cast(object, value.data), np.ndarray) or value.data.dtype.hasobject:
            raise SerializationError("波形にはobjectを含まないNumPy配列が必要です")

        # モデルのメタは辞書へ戻すが、主配列は参照のまま渡して大きなコピーを避ける。
        return {
            self._version_field: self._current_version,
            "metadata": self._metadata.to_dict(value.metadata, by_alias=False),
            "data": value.data,
            "retained_values": dict(value.retained_values),
        }


def copy_waveform(
    value: dict[str, Any],
    *,
    protect_data: bool,
) -> dict[str, Any]:
    """ メタは複製し、大きな波形配列は共有する。保存時のcastには読取専用で渡す。

    読込直後の配列は外部へ未公開なので、そのまま編集可能な所有配列として引き継ぐ。
    保存時はビューだけを読取専用にし、呼出元の配列の編集可否を変更しない。
    """
    array = value.get("data")
    if not isinstance(array, np.ndarray):
        raise SerializationError("波形のdataにはNumPy配列が必要です")
    array = cast(ArrayValue, array)
    shared = array.view() if protect_data else array
    if protect_data:
        shared.flags.writeable = False

    # 同じ配列を他の項目からも参照している場合を含め、deepcopyの対象から外す。
    return deepcopy(value, {id(array): shared})
