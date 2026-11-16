""" HDF5へ波形配列とJSONメタを保存する。h5pyはこの形式を使うときだけ必要。
"""
from __future__ import annotations

from dataclasses import dataclass
from importlib import import_module
from io import BytesIO
from pathlib import Path
from typing import Any, BinaryIO, Literal, cast

import numpy as np

from DataManager.errors import ConfigurationError, SerializationError
from DataManager.serializers.arrays import ArrayValue
from DataManager.serializers.json import parse_json_object, serialize_json_object


@dataclass(frozen=True)
class Hdf5DumpOptions:
    """ 配列の可逆圧縮。既定は書込時間を抑えるgzip level 1。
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


def _h5py() -> Any:
    """ 他の形式だけを使う環境ではh5pyを要求しない。
    """
    try:
        return import_module("h5py")
    except ImportError as error:
        raise ConfigurationError("HDF5にはrequirements-hdf5.txtの導入が必要です") from error


class Hdf5WaveformSerializer:
    """ V1以降の波形をHDF5へ変換する。ファイルの排他と置換はRepositoryへ任せる。

    dataは数値配列、metadataとretained_valuesはUTF-8のJSONで保持する。
    dump_to / load_fileは巨大なHDF5全体をbytesへ複製しないための追加入口。
    """

    def __init__(self, *, dump_options: Hdf5DumpOptions | None = None, version_field: str = "version"):
        if not version_field.strip() or "/" in version_field or version_field in (".", "..", "data", "metadata", "retained_values"):
            raise ConfigurationError("version_fieldには他の保存項目と異なる単一の名前が必要です")
        self._options = dump_options or Hdf5DumpOptions()
        self._version_field = version_field

    def _write(self, file: Any, value: dict[str, Any]):
        """ メタを先に検証し、配列はNumPyから直接データセットへ渡す。
        """
        version = value.get(self._version_field)
        array = value.get("data")
        expected = {self._version_field, "metadata", "data", "retained_values"}
        if type(version) is not int or not 1 <= version <= np.iinfo(np.int64).max:
            raise SerializationError("HDF5波形にはV1以降の整数版が必要です")
        if set(value) - expected:
            raise SerializationError("波形文書の追加項目はmetadataまたはretained_valuesへ入れてください")
        if not isinstance(array, np.ndarray):
            raise SerializationError("波形のdataにはNumPy配列が必要です")
        array = cast(ArrayValue, array)
        if array.dtype.kind not in "biufc":
            raise SerializationError("波形のdataには真偽値・整数・浮動小数・複素数のNumPy配列が必要です")
        metadata = value.get("metadata")
        retained = value.get("retained_values", {})
        if not isinstance(metadata, dict) or not isinstance(retained, dict):
            raise SerializationError("metadataとretained_valuesにはdictが必要です")
        texts = {
            "metadata": serialize_json_object(cast(dict[str, Any], metadata), ensure_ascii=False, indent=None),
            "retained_values": serialize_json_object(cast(dict[str, Any], retained), ensure_ascii=False, indent=None),
        }

        # スカラーはチャンク圧縮できない。配列だけを自動チャンク＋可逆圧縮にする。
        compression: dict[str, Any] = {}
        if array.ndim and self._options.compression == "gzip":
            compression = {"compression": "gzip", "compression_opts": self._options.compression_level, "shuffle": True}
        file.attrs["format"] = "data_manager.waveform"
        file.create_dataset(self._version_field, data=version, dtype="i8")
        for name, text in texts.items():
            file.create_dataset(name, data=text, dtype=_h5py().string_dtype(encoding="utf-8"))
        file.create_dataset("data", data=array, **compression)

    def dump_to(self, stream: BinaryIO, value: dict[str, Any]):
        """ Repositoryが用意した一時ファイルへ書く。streamの所有権は引き取らない。
        """
        h5py = _h5py()
        try:
            # HDF5を先に閉じてから、呼出側がstreamを同期・置換できるようにする。
            with h5py.File(stream, "w") as file:
                self._write(file, value)
        except (OSError, TypeError, ValueError, OverflowError) as error:
            raise SerializationError(f"HDF5波形を書き出せません: {error}") from error

    def dumps(self, value: dict[str, Any]) -> bytes:
        """ メモリ上でHDF5を生成する。通常のファイル保存はdump_toを使う。
        """
        stream = BytesIO()
        self.dump_to(stream, value)
        return stream.getvalue()

    def _read(self, file: Any) -> dict[str, Any]:
        """ 格納構造を確認し、ファイルを閉じても編集できる配列を返す。
        """
        h5py = _h5py()
        expected = {self._version_field, "metadata", "data", "retained_values"}
        if file.attrs.get("format") != "data_manager.waveform" or set(file.keys()) != expected:
            raise SerializationError("このHDF5は波形文書の格納構造ではありません")
        for name in expected:
            if not isinstance(file.get(name, getlink=True), h5py.HardLink) or not isinstance(file[name], h5py.Dataset):
                raise SerializationError("波形文書の項目にはファイル内のデータセットが必要です")
        version = file[self._version_field]
        if version.shape != () or version.dtype.kind not in "iu":
            raise SerializationError("HDF5の版は整数スカラーである必要があります")
        number = int(version[()])
        if number < 1:
            raise SerializationError("HDF5波形はV1以降です")

        # メタを先に解析し、巨大な配列の読込後に構造不正が判明することを避ける。
        result: dict[str, Any] = {self._version_field: number}
        for name in ("metadata", "retained_values"):
            dataset = file[name]
            if dataset.shape != () or h5py.check_string_dtype(dataset.dtype) is None:
                raise SerializationError(f"{name}はJSON文字列スカラーである必要があります")
            result[name] = parse_json_object(dataset.asstr()[()])
        dataset = file["data"]
        if dataset.dtype.kind not in "biufc":
            raise SerializationError("HDF5波形のdataは数値配列である必要があります")
        # 読取先を一度だけ確保する。スカラーでも格納時のバイト順を保持する。
        array = np.empty(dataset.shape, dtype=dataset.dtype)
        if array.size:
            dataset.read_direct(array)
        result["data"] = array
        return result

    def load_file(self, path: Path) -> dict[str, Any]:
        """ HDF5のファイル全体をbytesへ読み直さず、必要な項目を復元する。
        """
        h5py = _h5py()
        try:
            with h5py.File(path, "r") as file:
                return self._read(file)
        except (OSError, TypeError, ValueError, KeyError, UnicodeError) as error:
            raise SerializationError(f"HDF5波形を読み込めません: {error}") from error

    def loads(self, serialized: bytes) -> dict[str, Any]:
        """ バイト列から復元する。圧縮の設定はファイル自身から読み取る。
        """
        h5py = _h5py()
        try:
            with h5py.File(BytesIO(serialized), "r") as file:
                return self._read(file)
        except (OSError, TypeError, ValueError, KeyError, UnicodeError) as error:
            raise SerializationError(f"HDF5波形を読み込めません: {error}") from error
