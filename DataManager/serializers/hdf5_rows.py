""" 同じキーの行一覧を、列ごとのHDF5 datasetとして読み書きする。
"""
from __future__ import annotations

from collections.abc import Generator, Sequence
from io import BytesIO
import json
from pathlib import Path
from typing import Any, BinaryIO, cast

import numpy as np

from DataManager.documents import RowsDocument, normalize_row_slice
from DataManager.errors import ConfigurationError, SerializationError
from DataManager.model_conversion import ModelBinding, ModelValue
from DataManager.serializers.arrays import ArrayValue
from DataManager.serializers.json import parse_json_value
from DataManager.serializers.hdf5_values import Hdf5DumpOptions, get_h5py, read_metadata, validate_hdf5_name, write_metadata


class Hdf5RowsSerializer:
    """ 本文は列dataset、メタはattrs主体で保持し、モデルの復元はModelBindingへ任せる。

    Noneの位置はnullsへ分け、0・False・空文字・NaNと混同しない。
    子dict / listの列にはJSONの印を付け、通常の文字列列と区別して復元する。
    任意オブジェクトの暗黙の文字列化は行わない。
    """

    def __init__(self,
        *,
        dump_options: Hdf5DumpOptions | None = None,
    ):
        self._options = dump_options or Hdf5DumpOptions()

    @property
    def encoding(self) -> str | None:
        """ テキストへ変換せず、バイナリのままRepositoryと受け渡す。
        """
        return None

    def validate_model_configuration(self,
        model_binding: ModelBinding[ModelValue],
    ):
        """ 復元先は単一モデルかdictに限定する。本文からモデル種別を推測しない。
        """
        if model_binding.data_mode == "mixed":
            raise ConfigurationError("HDF5の表は単一モデルまたはdict一覧を指定してください")

    def _column_array(self,
        name: str,
        values: list[Any],
    ) -> ArrayValue:
        """ 列全体から型を選び、数値の桁落ちや任意の文字列化を避ける。
        """
        # Noneを型の判定から除く。欠損位置は別のmaskで保存するため、0や空文字と混同しない。
        present = [value for value in values if value is not None]
        types = {cast(type[Any], type(value)) for value in present}
        if not types:
            return np.zeros(len(values), dtype=np.float64)
        if types == {str}:
            if any("\x00" in value for value in present):
                raise SerializationError(f"列{name}: 文字列にNULは使えません")
            encoded = [b"" if value is None else value.encode("utf-8") for value in values]
            width = max(1, max(map(len, encoded)))
            dtype = get_h5py().string_dtype("utf-8", length=width)
            return np.asarray(encoded, dtype=dtype)
        if types == {bool}:
            return np.asarray([False if value is None else value for value in values], dtype=np.bool_)

        # 整数列は符号と範囲で保存型を選び、数値が丸められる変換は行わない。
        if types == {int}:
            low, high = min(present), max(present)
            if low < -(2**63) or high >= 2**64 or (low < 0 and high >= 2**63):
                raise SerializationError(f"列{name}: HDF5の64bit整数へ損失なく保存できません")
            dtype = np.uint64 if high >= 2**63 else np.int64
            return np.asarray([0 if value is None else value for value in values], dtype=dtype)

        # intとfloatの混在だけは数値列へまとめ、float化で整数の精度が落ちないかを確認する。
        if types <= {int, float}:
            if any(type(value) is int and int(float(value)) != value for value in present):
                raise SerializationError(f"列{name}: intとfloatの混在で整数の桁落ちが生じます")
            return np.asarray([0.0 if value is None else value for value in values], dtype=np.float64)
        raise SerializationError(f"列{name}: int・float・bool・str・Noneの単一値で揃えてください")

    def _encode_column(self,
        name: str,
        values: list[Any],
    ) -> tuple[ArrayValue, bool]:
        """ 入れ子の列だけJSONへ変換し、復元用の印を呼出側へ返す。
        """
        present = [value for value in values if value is not None]
        structured = any(isinstance(value, (dict, list)) for value in present)
        if not structured:
            return self._column_array(name, values), False
        if not all(isinstance(value, (dict, list)) for value in present):
            raise SerializationError(f"列{name}: 子dict・listと単一値は混在できません")

        encoded: list[str | None] = []
        for value in values:
            text = json.dumps(value, ensure_ascii=False, allow_nan=False)
            # intキーやtupleを勝手に変換してしまうJSONの補正も、保存前に検出する。
            if parse_json_value(text) != value:
                raise SerializationError(f"列{name}: JSONで元の構造を保持できません")
            encoded.append(text if value is not None else None)
        return self._column_array(name, encoded), True

    def _write(self,
        file: Any,
        rows: list[dict[str, Any]],
        metadata: dict[str, Any],
    ):
        """ メタ・本文・欠損位置を役割で分け、同じキーの各行を列へ並べ替える。
        """
        # メタ・各列・欠損位置の格納先を作り、空一覧でも行数を記録する。
        file.attrs["format"] = "data_manager.rows"
        write_metadata(file, "metadata", metadata)
        data = file.create_group("rows", track_order=True)
        nulls = file.create_group("nulls", track_order=True)
        data.attrs["row_count"] = len(rows)

        # 列の集合は全行で一致させる。後続行だけのキーを黙って落とすことを防ぐ。
        columns = list(rows[0]) if rows else []
        expected = set(columns)
        if any(set(row) != expected for row in rows):
            raise SerializationError("HDF5の本文は全行で同じキーを持つ必要があります")

        # 型変換と欠損の表現を列ごとに完結させ、本文の先頭行を型情報として扱わない。
        for name in columns:
            validate_hdf5_name(name)
            values = [row[name] for row in rows]
            array, structured = self._encode_column(name, values)
            dataset = data.create_dataset(name, data=array, **self._options.dataset_kwargs())
            if structured:
                dataset.attrs["encoding"] = "json"
            mask = np.asarray([value is None for value in values], dtype=np.bool_)
            if mask.any():
                nulls.create_dataset(name, data=mask, **self._options.dataset_kwargs())

    def _read(self,
        file: Any,
        row_slice: slice | None = None,
    ) -> RowsDocument[dict[str, Any], dict[str, Any]]:
        """ 列と欠損位置を照合してから、元の行の順序でdict一覧へ戻す。
        """
        h5py = get_h5py()
        if file.attrs.get("format") != "data_manager.rows" or set(file.keys()) != {"rows", "nulls", "metadata"}:
            raise SerializationError("このHDF5は行一覧の格納構造ではありません")
        metadata = read_metadata(file, "metadata")
        for name in ("rows", "nulls"):
            if not isinstance(file.get(name, getlink=True), h5py.HardLink) or not isinstance(file[name], h5py.Group):
                raise SerializationError("rowsとnullsにはファイル内のgroupが必要です")
        data, nulls = file["rows"], file["nulls"]
        count = data.attrs.get("row_count")
        if not isinstance(count, (int, np.integer)) or isinstance(count, (bool, np.bool_)) or count < 0:
            raise SerializationError("row_countには0以上の整数が必要です")
        count = int(cast(Any, count))
        if set(nulls.keys()) - set(data.keys()):
            raise SerializationError("本文にない列の欠損情報があります")

        # 必要な行の入れ物だけを確保し、本文と欠損マスクへ同じ範囲を適用する。
        selection = normalize_row_slice(row_slice, count)
        rows: list[dict[str, Any]] = [{} for _ in range(selection.start, selection.stop, selection.step)]

        for name in data:
            if not isinstance(data.get(name, getlink=True), h5py.HardLink) or not isinstance(data[name], h5py.Dataset):
                raise SerializationError("本文の各列にはdatasetが必要です")
            dataset = data[name]
            if dataset.shape != (count,) or dataset.dtype.kind not in "biufS":
                raise SerializationError(f"列{name}: 行数または値の型が不正です")
            encoding = dataset.attrs.get("encoding", "native")
            if encoding not in ("native", "json") or (encoding == "json" and dataset.dtype.kind != "S"):
                raise SerializationError(f"列{name}: 不明な値の格納方法です")

            # 列の値を読み、同じ範囲の欠損マスクでNoneを戻す。
            values = dataset.asstr()[selection].tolist() if dataset.dtype.kind == "S" else dataset[selection].tolist()
            if name in nulls:
                if not isinstance(nulls.get(name, getlink=True), h5py.HardLink) or not isinstance(nulls[name], h5py.Dataset):
                    raise SerializationError(f"列{name}: 欠損情報にはdatasetが必要です")
                mask = nulls[name]
                if mask.shape != (count,) or mask.dtype.kind != "b":
                    raise SerializationError(f"列{name}: 欠損情報が本文と一致しません")
                values = [None if missing else value for value, missing in zip(values, mask[selection].tolist(), strict=True)]

            if encoding == "json":
                # 印の付いた列だけを構造へ戻し、通常の文字列はそのまま保持する。
                values = [parse_json_value(value) if value is not None else None for value in values]
                if any(value is not None and not isinstance(value, (dict, list)) for value in values):
                    raise SerializationError(f"列{name}: JSON列には子dict・listが必要です")
            for row, value in zip(rows, values, strict=True):
                row[name] = value
        return RowsDocument(metadata=metadata, rows=rows)

    def _restore_rows(self,
        document: RowsDocument[dict[str, Any], dict[str, Any]],
        model_binding: ModelBinding[ModelValue],
    ) -> RowsDocument[dict[str, Any], ModelValue]:
        """ ファイル・bytesのどちらから読んでも同じモデル検証を通す。
        """
        return RowsDocument(metadata=document.metadata, rows=[model_binding.restore_value(row) for row in document.rows])

    def load_file(self,
        path: Path,
        model_binding: ModelBinding[ModelValue],
        *,
        row_slice: slice | None = None,
    ) -> RowsDocument[dict[str, Any], ModelValue]:
        """ 必要な行だけをdatasetから読み、ファイル全体のbytes化を省く。
        """
        self.validate_model_configuration(model_binding)
        try:
            with get_h5py().File(path, "r") as file:
                document = self._read(file, row_slice)
            return self._restore_rows(document, model_binding)
        except FileNotFoundError:
            raise
        except (OSError, TypeError, ValueError, KeyError, UnicodeError) as error:
            raise SerializationError(f"HDF5の行一覧を読み込めません: {error}") from error

    def iter_file(self,
        path: Path,
        model_binding: ModelBinding[ModelValue],
        *,
        chunk_size: int,
    ) -> Generator[RowsDocument[dict[str, Any], ModelValue], None, None]:
        """ 一つの読取ファイルから行を分割取得する。呼出側が反復中のロックを保持する。
        """
        self.validate_model_configuration(model_binding)
        if type(chunk_size) is not int or chunk_size <= 0:
            raise ValueError("chunk_sizeには正の整数を指定してください")
        try:
            with get_h5py().File(path, "r") as file:
                # 本文を取得せず構造を確かめ、同じファイルの範囲を順に読む。
                self._read(file, slice(0, 0))
                count = int(file["rows"].attrs["row_count"])
                for start in range(0, count, chunk_size):
                    yield self._restore_rows(self._read(file, slice(start, start + chunk_size)), model_binding)
        except FileNotFoundError:
            raise
        except (OSError, TypeError, ValueError, KeyError, UnicodeError) as error:
            raise SerializationError(f"HDF5の行一覧を分割読込できません: {error}") from error

    def dump_to(self,
        stream: BinaryIO,
        rows: Sequence[ModelValue],
        model_binding: ModelBinding[ModelValue],
        *,
        metadata: dict[str, Any],
    ):
        """ Repositoryの一時ファイルへ直接書き、完成したbytesの二重保持を省く。
        """
        self.validate_model_configuration(model_binding)
        try:
            records = [model_binding.to_dict(row, by_alias=False) for row in rows]
            with get_h5py().File(stream, "w") as file:
                self._write(file, records, metadata)
        except (OSError, TypeError, ValueError, OverflowError) as error:
            raise SerializationError(f"HDF5の行一覧を書き出せません: {error}") from error

    def dumps_document(self,
        rows: Sequence[ModelValue],
        model_binding: ModelBinding[ModelValue],
        *,
        metadata: dict[str, Any],
    ) -> bytes:
        """ モデルを辞書へ揃え、HDF5バイト列を生成する。
        """
        stream = BytesIO()
        self.dump_to(stream, rows, model_binding, metadata=metadata)
        return stream.getvalue()

    def loads_document(self,
        serialized_text: bytes,
        model_binding: ModelBinding[ModelValue],
    ) -> RowsDocument[dict[str, Any], ModelValue]:
        """ 文書を読み、本文を構成済みのモデルかdictへ復元する。
        """
        self.validate_model_configuration(model_binding)
        h5py = get_h5py()

        # bytesからも直接ファイル読取と同じ格納構造・モデル検証を通し、入口による解釈の違いを作らない。
        try:
            with h5py.File(BytesIO(serialized_text), "r") as file:
                document = self._read(file)
            return self._restore_rows(document, model_binding)
        except (OSError, TypeError, ValueError, KeyError, UnicodeError) as error:
            raise SerializationError(f"HDF5の行一覧を読み込めません: {error}") from error

    def dumps(self,
        rows: Sequence[ModelValue],
        model_binding: ModelBinding[ModelValue],
    ) -> bytes:
        """ 行だけを保存する場合は、空のメタを持つ文書を作る。
        """
        return self.dumps_document(rows, model_binding, metadata={})

    def loads(self,
        serialized_text: bytes,
        model_binding: ModelBinding[ModelValue],
    ) -> list[ModelValue]:
        """ 行だけを取得する。メタも必要ならloads_documentを使う。
        """
        return self.loads_document(serialized_text, model_binding).rows
