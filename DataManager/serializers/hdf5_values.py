""" HDF5の共通設定とメタの表現。小さな値はattrs、構造を持つ値はJSON datasetで保持する。
"""
from dataclasses import dataclass
from importlib import import_module
import json
from typing import Any, Literal, cast

import numpy as np

from DataManager.errors import ConfigurationError, SerializationError
from DataManager.serializers.json import parse_json_object, parse_json_value


@dataclass(frozen=True)
class Hdf5DumpOptions:
    """ datasetの可逆圧縮。既定は書込時間を抑えるgzip level 1。
    """

    compression: Literal["none", "gzip"] = "gzip"
    compression_level: int = 1

    def __post_init__(self):
        """ HDF5へ渡す圧縮設定を確認する。
        """
        if self.compression not in ("none", "gzip"):
            raise ConfigurationError("compressionはnoneまたはgzipです")
        if type(self.compression_level) is not int or not 0 <= self.compression_level <= 9:
            raise ConfigurationError("compression_levelは0〜9の整数です")

    def dataset_kwargs(self) -> dict[str, Any]:
        """ 非圧縮では追加引数を渡さず、圧縮時だけ自動チャンクを使う。
        """
        if self.compression == "none":
            return {}
        return {"compression": "gzip", "compression_opts": self.compression_level, "shuffle": True}


def get_h5py() -> Any:
    """ HDF5を使う時点でだけ追加依存を要求する。
    """
    try:
        return import_module("h5py")
    except ImportError as error:
        raise ConfigurationError("HDF5にはrequirements-hdf5.txtの導入が必要です") from error


def validate_hdf5_name(name: str):
    """ キーを勝手に階層化せず、単独のHDF5名として扱えることを確認する。
    """
    if not isinstance(cast(object, name), str) or not name or name in (".", "..") or "/" in name or "\x00" in name:
        raise SerializationError("HDF5の項目名は空でなく、/やNULを含まない単独の名前が必要です")


def write_metadata(
    parent: Any,
    name: str,
    metadata: dict[str, Any],
):
    """ メタを属性へ保存する。attrsで表現できない構造は名前付きJSON datasetへ残す。
    """
    h5py = get_h5py()
    group = parent.create_group(name, track_order=True)
    for key, value in metadata.items():
        validate_hdf5_name(key)
        attribute_value: Any = value
        # attrsで損失なく表現できる値を優先し、それ以外の項目だけJSONへ切り替える。
        use_json = False

        # Noneは文字列に置換せず、HDF5のNULL dataspaceで区別する。
        if value is None:
            attribute_value = h5py.Empty("u1")
        elif isinstance(value, dict):
            use_json = True
        elif isinstance(value, list):
            types = {cast(type[Any], type(item)) for item in cast(list[Any], value)}
            if not types or (len(types) == 1 and types <= {str, bool, int, float}):
                dtype = h5py.string_dtype("utf-8") if types == {str} else None
                if types == {int}:
                    integers = cast(list[int], value)
                    low, high = min(integers), max(integers)
                    use_json = low < -(2**63) or high >= 2**64 or (low < 0 and high >= 2**63)
                    dtype = np.uint64 if high >= 2**63 else np.int64
                if not use_json:
                    attribute_value = np.asarray(cast(list[Any], value), dtype=cast(Any, dtype))
            else:
                use_json = True
        elif type(value) is int:
            use_json = not -(2**63) <= value < 2**64
        elif not isinstance(value, (str, bool, float)):
            raise SerializationError(f"メタ{key}: 保存できない値の型です: {type(value).__name__}")

        # NULを含む文字列も、切捨てや置換をせずJSONへ退避する。
        if isinstance(value, str) and "\x00" in value:
            use_json = True
        if isinstance(value, list) and any(isinstance(item, str) and "\x00" in item for item in cast(list[Any], value)):
            use_json = True
        if use_json:
            text = json.dumps(value, ensure_ascii=False, allow_nan=False)
            group.create_dataset(key, data=text, dtype=h5py.string_dtype("utf-8"))
        else:
            group.attrs[key] = attribute_value


def _attribute_value(value: Any) -> Any:
    """ NumPyの属性値をPythonの値へ戻し、NULLと空配列を混同しない。
    """
    if isinstance(value, get_h5py().Empty):
        return None
    if isinstance(value, np.ndarray):
        return _attribute_value(cast(Any, value).tolist())
    if isinstance(value, np.generic):
        return _attribute_value(value.item())
    if isinstance(value, list):
        return [_attribute_value(item) for item in cast(list[Any], value)]
    if isinstance(value, bytes):
        return value.decode("utf-8")
    return value


def read_metadata(
    parent: Any,
    name: str,
) -> dict[str, Any]:
    """ attrsと構造メタを合わせて辞書へ戻す。従来のJSONメタdatasetも読める。
    """
    h5py = get_h5py()
    if not isinstance(parent.get(name, getlink=True), h5py.HardLink):
        raise SerializationError("メタはファイル内の項目である必要があります")
    node = parent[name]

    # 旧形式のJSONスカラーdatasetは、そのまま辞書へ復元して読込互換を保つ。
    if isinstance(node, h5py.Dataset):
        if node.shape != () or h5py.check_string_dtype(node.dtype) is None:
            raise SerializationError("従来メタはJSON文字列スカラーである必要があります")
        return parse_json_object(node.asstr()[()])
    if not isinstance(node, h5py.Group):
        raise SerializationError("メタには属性を持つgroupが必要です")

    # 現在形式はattrsを先に戻し、構造を持つ項目のJSON datasetを同じメタ辞書へ加える。
    values = {key: _attribute_value(value) for key, value in node.attrs.items()}
    for key in node:
        if key in values:
            raise SerializationError(f"メタ{key}: 属性とdatasetの名前が重複しています")
        if not isinstance(node.get(key, getlink=True), h5py.HardLink) or not isinstance(node[key], h5py.Dataset):
            raise SerializationError("構造メタにはJSON datasetが必要です")
        dataset = node[key]
        if dataset.shape != () or h5py.check_string_dtype(dataset.dtype) is None:
            raise SerializationError("構造メタはJSON文字列スカラーである必要があります")
        values[key] = parse_json_value(dataset.asstr()[()])
    return values
