""" 配列をNPZへ保存する共通処理。圧縮方式は書込時に選び、読取時はZIP情報に従う。
"""
from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from typing import Any, BinaryIO, Literal, cast
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile

import numpy as np
from numpy.typing import NDArray

from DataManager.errors import ConfigurationError, SerializationError
from DataManager.serializers.json import parse_json_object, serialize_json_object

ArrayValue = NDArray[Any]


@dataclass(frozen=True)
class ArrayDumpOptions:
    """ NPZ出力の圧縮設定。読込条件には使わない。
    """

    compression: Literal["none", "deflate"] = "deflate"
    compression_level: int | None = None

    def __post_init__(self):
        """ 圧縮方式と強さの組み合わせだけを確認する。
        """
        if self.compression not in ("none", "deflate"):
            raise ConfigurationError("compressionはnoneまたはdeflateです")
        if self.compression_level is not None:
            if self.compression != "deflate" or type(self.compression_level) is not int or not 0 <= self.compression_level <= 9:
                raise ConfigurationError("compression_levelはdeflateのときだけ0〜9で指定してください")


def dump_archive(array: ArrayValue, options: ArrayDumpOptions, manifest: dict[str, Any] | None = None) -> bytes:
    """ NPY本体と任意のJSONメタを、一つのNPZへ書き出す。
    """
    if not isinstance(cast(object, array), np.ndarray) or array.dtype.hasobject:
        raise SerializationError("配列にはobjectを含まないNumPy配列が必要です")
    output = BytesIO()
    compression = ZIP_STORED if options.compression == "none" else ZIP_DEFLATED

    # NPYの標準形式でdtypeとshapeを保持し、ZIPの層だけで圧縮する。
    try:
        with ZipFile(output, "w", compression=compression, compresslevel=options.compression_level, allowZip64=True) as archive:
            with archive.open("data.npy", "w", force_zip64=True) as stream:
                np.save(cast(BinaryIO, stream), array, allow_pickle=False)
            if manifest is not None:
                text = serialize_json_object(manifest, ensure_ascii=False, indent=None)
                archive.writestr("manifest.json", text.encode("utf-8"))
    except (TypeError, ValueError, OSError) as error:
        raise SerializationError(f"NPZへ変換できません: {error}") from error
    return output.getvalue()


def load_archive(serialized: bytes, *, with_manifest: bool) -> tuple[ArrayValue, dict[str, Any]]:
    """ 圧縮済み・非圧縮を同じ入口で読み、呼出側へ独立した配列を返す。
    """
    expected = {"data.npy", "manifest.json"} if with_manifest else {"data.npy"}
    try:
        # 配列だけのファイルと波形メタ付きのファイルを、取り違えて読まない。
        with ZipFile(BytesIO(serialized)) as archive:
            names = archive.namelist()
            if len(names) != len(expected) or set(names) != expected:
                raise SerializationError("NPZの格納項目がこのSerializerの形式と一致しません")
            with archive.open("data.npy") as stream:
                if stream.read(6) != b"\x93NUMPY":
                    raise SerializationError("data.npyはNPY形式である必要があります")
                stream.seek(0)
                array = cast(ArrayValue, np.load(cast(BinaryIO, stream), allow_pickle=False))
                if stream.read(1):
                    raise SerializationError("data.npyの末尾に余分なデータがあります")
            metadata = parse_json_object(archive.read("manifest.json").decode("utf-8")) if with_manifest else {}
    except (BadZipFile, ValueError, OSError, EOFError, UnicodeError, RuntimeError) as error:
        raise SerializationError(f"NPZを復元できません: {error}") from error
    return array, metadata


class NpzArraySerializer:
    """ 配列一つをNPZへ変換する。保存設定に関係なく圧縮済み・非圧縮を読み込む。
    """

    def __init__(self, *, dump_options: ArrayDumpOptions | None = None):
        self._dump_options = dump_options or ArrayDumpOptions()

    def dumps(self, value: ArrayValue) -> bytes:
        """ 配列を、設定した圧縮方式でバイト列へ変換する。
        """
        return dump_archive(value, self._dump_options)

    def loads(self, serialized: bytes) -> ArrayValue:
        """ 格納された圧縮方式に従って配列を復元する。
        """
        return load_archive(serialized, with_manifest=False)[0]
