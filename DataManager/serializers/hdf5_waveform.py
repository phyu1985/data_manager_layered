""" HDF5へ波形配列とattrs主体のメタを保存する。h5pyはこの形式を使うときだけ必要。
"""
from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import Any, BinaryIO, cast

import numpy as np

from DataManager.errors import ConfigurationError, SerializationError
from DataManager.serializers.arrays import ArrayValue
from DataManager.serializers.hdf5_values import Hdf5DumpOptions, get_h5py, read_metadata, write_metadata
from DataManager.serializers.json import parse_json_object, serialize_json_object


class Hdf5WaveformSerializer:
    """ V1以降の波形をHDF5へ変換する。ファイルの排他と置換はRepositoryへ任せる。

    dataは数値配列、metadataはattrs主体、retained_valuesはUTF-8のJSONで保持する。
    dump_to / load_fileは巨大なHDF5全体をbytesへ複製しないための追加入口。
    """

    def __init__(self,
        *,
        dump_options: Hdf5DumpOptions | None = None,
        version_field: str = "version",
    ):
        if not version_field.strip() or "/" in version_field or "\x00" in version_field or version_field in (".", "..", "format", "data", "metadata", "retained_values"):
            raise ConfigurationError("version_fieldには他の保存項目と異なる単一の名前が必要です")
        self._options = dump_options or Hdf5DumpOptions()
        self._version_field = version_field

    def _write(self,
        file: Any,
        value: dict[str, Any],
    ):
        """ メタを先に検証し、配列はNumPyから直接データセットへ渡す。
        """
        # 文書の版と配列型を先に確かめ、V0バイナリ用の値を別形式として誤保存しない。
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

        # メタと維持項目を分けて検証し、配列の読書きへ入る前に保存できる内容かを確定する。
        metadata = value.get("metadata")
        retained = value.get("retained_values", {})
        if not isinstance(metadata, dict) or not isinstance(retained, dict):
            raise SerializationError("metadataとretained_valuesにはdictが必要です")
        retained_text = serialize_json_object(cast(dict[str, Any], retained), ensure_ascii=False, indent=None)

        # スカラーはチャンク圧縮できない。配列だけを自動チャンク＋可逆圧縮にする。
        compression = self._options.dataset_kwargs() if array.ndim else {}

        # 小さなメタは共通のattrs表現へ、主配列はdtype・shapeを保ったdatasetへ渡す。
        file.attrs["format"] = "data_manager.waveform"
        file.attrs[self._version_field] = version
        write_metadata(file, "metadata", cast(dict[str, Any], metadata))
        file.create_dataset("retained_values", data=retained_text, dtype=get_h5py().string_dtype(encoding="utf-8"))
        file.create_dataset("data", data=array, **compression)

    def dump_to(self,
        stream: BinaryIO,
        value: dict[str, Any],
    ):
        """ Repositoryが用意した一時ファイルへ書く。streamの所有権は引き取らない。
        """
        h5py = get_h5py()
        try:
            # HDF5を先に閉じてから、呼出側がstreamを同期・置換できるようにする。
            with h5py.File(stream, "w") as file:
                self._write(file, value)
        except (OSError, TypeError, ValueError, OverflowError) as error:
            raise SerializationError(f"HDF5波形を書き出せません: {error}") from error

    def dumps(self,
        value: dict[str, Any],
    ) -> bytes:
        """ メモリ上でHDF5を生成する。通常のファイル保存はdump_toを使う。
        """
        stream = BytesIO()
        self.dump_to(stream, value)
        return stream.getvalue()

    def _read(self,
        file: Any,
    ) -> dict[str, Any]:
        """ 格納構造を確認し、ファイルを閉じても編集できる配列を返す。
        """
        h5py = get_h5py()
        # 以前のJSONメタdataset版も読む。新しい保存では版・小さなメタをattrsへ置く。
        legacy = self._version_field not in file.attrs
        expected = {"metadata", "data", "retained_values"}
        if legacy:
            expected.add(self._version_field)
        if file.attrs.get("format") != "data_manager.waveform" or set(file.keys()) != expected:
            raise SerializationError("このHDF5は波形文書の格納構造ではありません")
        for name in expected - {"metadata"}:
            if not isinstance(file.get(name, getlink=True), h5py.HardLink) or not isinstance(file[name], h5py.Dataset):
                raise SerializationError("波形文書の項目にはファイル内のデータセットが必要です")
        if legacy:
            dataset = file[self._version_field]
            if dataset.shape != () or dataset.dtype.kind not in "iu":
                raise SerializationError("HDF5の版は整数スカラーである必要があります")
            version = dataset[()]
        else:
            version = file.attrs[self._version_field]
        if not isinstance(version, (int, np.integer)) or isinstance(version, (bool, np.bool_)) or int(cast(Any, version)) < 1:
            raise SerializationError("HDF5波形の版はV1以降の整数です")

        # メタを先に解析し、巨大な配列を読んでから構造不正が判明することを避ける。
        retained = file["retained_values"]
        if retained.shape != () or h5py.check_string_dtype(retained.dtype) is None:
            raise SerializationError("retained_valuesはJSON文字列スカラーである必要があります")
        result: dict[str, Any] = {
            self._version_field: int(cast(Any, version)),
            "metadata": read_metadata(file, "metadata"),
            "retained_values": parse_json_object(retained.asstr()[()]),
        }
        dataset = file["data"]
        if dataset.dtype.kind not in "biufc":
            raise SerializationError("HDF5波形のdataは数値配列である必要があります")
        # 読取先を一度だけ確保する。スカラーでも格納時のバイト順を保持する。
        array = np.empty(dataset.shape, dtype=dataset.dtype)
        if array.size:
            dataset.read_direct(array)
        result["data"] = array
        return result

    def load_file(self,
        path: Path,
    ) -> dict[str, Any]:
        """ HDF5のファイル全体をbytesへ読み直さず、必要な項目を復元する。
        """
        h5py = get_h5py()
        try:
            with h5py.File(path, "r") as file:
                return self._read(file)
        except (OSError, TypeError, ValueError, KeyError, UnicodeError) as error:
            raise SerializationError(f"HDF5波形を読み込めません: {error}") from error

    def loads(self,
        serialized: bytes,
    ) -> dict[str, Any]:
        """ バイト列から復元する。圧縮の設定はファイル自身から読み取る。
        """
        h5py = get_h5py()
        try:
            with h5py.File(BytesIO(serialized), "r") as file:
                return self._read(file)
        except (OSError, TypeError, ValueError, KeyError, UnicodeError) as error:
            raise SerializationError(f"HDF5波形を読み込めません: {error}") from error
