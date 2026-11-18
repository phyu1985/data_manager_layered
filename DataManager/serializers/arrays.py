""" 配列一つをNPZへ保存する。圧縮方式は書込時に選び、読取時はZIP情報に従う。
"""
from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from typing import Any, BinaryIO, Literal, cast
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile

import numpy as np
from numpy.typing import NDArray

from DataManager.errors import ConfigurationError, SerializationError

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


class NpzArraySerializer:
    """ 配列一つをNPZへ変換する。保存設定に関係なく圧縮済み・非圧縮を読み込む。
    """

    def __init__(self,
        *,
        dump_options: ArrayDumpOptions | None = None,
    ):
        self._dump_options = dump_options or ArrayDumpOptions()

    def dumps(self,
        value: ArrayValue,
    ) -> bytes:
        """ 配列を、設定した圧縮方式でバイト列へ変換する。
        """
        if not isinstance(cast(object, value), np.ndarray) or value.dtype.hasobject:
            raise SerializationError("配列にはobjectを含まないNumPy配列が必要です")

        # object配列を拒否したうえで、配列の表現を変えずに外側の圧縮方式だけを選ぶ。
        options = self._dump_options
        output = BytesIO()
        compression = ZIP_STORED if options.compression == "none" else ZIP_DEFLATED

        # NPYの標準形式でdtypeとshapeを保持し、ZIPの層だけで圧縮する。
        try:
            with ZipFile(output, "w", compression=compression, compresslevel=options.compression_level, allowZip64=True) as archive:
                with archive.open("data.npy", "w", force_zip64=True) as stream:
                    np.save(cast(BinaryIO, stream), value, allow_pickle=False)
        except (TypeError, ValueError, OSError) as error:
            raise SerializationError(f"NPZへ変換できません: {error}") from error
        return output.getvalue()

    def loads(self,
        serialized: bytes,
    ) -> ArrayValue:
        """ 圧縮済み・非圧縮を同じ入口で読み、独立した配列を返す。
        """
        try:
            # 配列以外の格納物を黙って捨てない。別のNPZ形式との取り違えを検出する。
            with ZipFile(BytesIO(serialized)) as archive:
                names = archive.namelist()
                if names != ["data.npy"]:
                    raise SerializationError("NPZの格納項目がこのSerializerの形式と一致しません")
                with archive.open("data.npy") as stream:
                    if stream.read(6) != b"\x93NUMPY":
                        raise SerializationError("data.npyはNPY形式である必要があります")
                    stream.seek(0)
                    array = cast(ArrayValue, np.load(cast(BinaryIO, stream), allow_pickle=False))
                    if stream.read(1):
                        raise SerializationError("data.npyの末尾に余分なデータがあります")
        except (BadZipFile, ValueError, OSError, EOFError, UnicodeError, RuntimeError) as error:
            raise SerializationError(f"NPZを復元できません: {error}") from error

        # アーカイブを閉じた後も使える、読み込み済みのNumPy配列を返す。
        return array
