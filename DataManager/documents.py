""" 行形式で共通に使う、ファイルのメタ情報と本文の受け渡し形式。
"""
from dataclasses import dataclass
from typing import Generic, TypeVar, cast

from DataManager.model_conversion import ModelValue, SerializableValue


MetadataValue = TypeVar("MetadataValue", bound=SerializableValue)


@dataclass(frozen=True)
class RowsDocument(Generic[MetadataValue, ModelValue]):
    """ 一度の読込・保存で扱うメタ情報と行一覧。入出力処理や保存状態を持たない。

    項目は値の受け渡し用に公開する。frozenは項目の再代入だけを禁止し、
    中のモデル・辞書・リストまで読み取り専用にするものではない。
    """

    metadata: MetadataValue
    rows: list[ModelValue]



def normalize_row_slice(
    row_slice: slice | None,
    count: int,
) -> slice:
    """ 行範囲を正のstepへ揃える。HDF5と通常一覧で同じ選択規則を使う。
    """
    if row_slice is None:
        return slice(0, count, 1)
    if not isinstance(cast(object, row_slice), slice):
        raise ValueError("row_sliceにはsliceを指定してください")
    if any(value is not None and type(value) is not int for value in (row_slice.start, row_slice.stop, row_slice.step)):
        raise ValueError("row_sliceのstart / stop / stepには整数を指定してください")
    if row_slice.step is not None and row_slice.step <= 0:
        raise ValueError("row_sliceのstepには正の整数を指定してください")

    # 負の位置や範囲外の指定を実際の行数へ揃える。逆向きの空範囲もHDF5で読める形にする。
    start, stop, step = row_slice.indices(count)
    return slice(start, max(start, stop), step)
