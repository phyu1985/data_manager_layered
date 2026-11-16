""" V0の独自波形を辞書へ接続する。以前のNPZ例の読書きも互換用に残す。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Literal, cast

import numpy as np

from DataManager.errors import ConfigurationError, SerializationError
from DataManager.serializers.arrays import ArrayDumpOptions, ArrayValue, dump_archive, load_archive
from DataManager.waveform import BinaryWaveformSerializer, WaveformArray, WaveformObject, WaveformOptions, read_channel_order


class BinaryWaveformDocumentSerializer:
    """ 既存V0の読書きを、版変換で扱うmetadata / dataの辞書へ接続する。
    """

    def __init__(self, *, options: WaveformOptions, version_field: str = "version"):
        self._serializer = BinaryWaveformSerializer(options=options)
        self._channel_source: Literal["auto", "list", "mask"] = options.channel_source
        self._version_field = version_field

    def _document(self, value: WaveformObject) -> dict[str, Any]:
        """ 読み取った順序とヘッダを保ち、V0の文書を作る。
        """
        return {
            self._version_field: 0,
            "metadata": {**value.header, "channels": list(value.channel_order)},
            "data": value.data, "retained_values": dict(value.meta),
        }

    def load_file(self, path: Path) -> dict[str, Any]:
        """ 拡張子による復号選択を保ち、ファイルからV0を読む。
        """
        return self._document(self._serializer.load_file(path))

    def loads(self, serialized: bytes) -> dict[str, Any]:
        """ バイト列からV0を読む。メモリ入力の復号方式はoptionsへ明示する。
        """
        return self._document(self._serializer.loads(serialized))

    def dumps(self, value: dict[str, Any]) -> bytes:
        """ downcast済みのV0を、正式なヘッダ生成処理へ渡す。
        """
        if type(value.get(self._version_field)) is not int or value[self._version_field] != 0:
            raise ConfigurationError("独自波形はV0専用です。for_version(0)を指定してください")
        metadata = value.get("metadata")
        array = value.get("data")
        retained = value.get("retained_values", {})
        if not isinstance(metadata, dict) or not isinstance(array, np.ndarray) or not isinstance(retained, dict):
            raise SerializationError("V0のmetadata、data、retained_valuesの構造が不正です")
        metadata = cast(dict[str, Any], metadata)
        retained = cast(dict[str, Any], retained)
        channels = read_channel_order(metadata, source=self._channel_source)
        legacy = WaveformObject(
            header=metadata, data=cast(WaveformArray, array), channel_order=channels,
            path=Path("<memory>"), meta=retained,
        )
        return self._serializer.dumps(legacy)


class NpzWaveformSerializer:
    """ 以前のNPZ例との互換用。現在のV1標準例はHdf5WaveformSerializerを使う。
    """

    def __init__(self, *, dump_options: ArrayDumpOptions | None = None, version_field: str = "version"):
        self._dump_options = dump_options or ArrayDumpOptions()
        self._version_field = version_field

    def dumps(self, value: dict[str, Any]) -> bytes:
        """ 配列を独立した項目として圧縮し、メタをJSONとして一緒に保存する。
        """
        version = value.get(self._version_field)
        if type(version) is not int or version < 1:
            raise ConfigurationError("メタ付きNPZにはV1以降を指定してください")
        array = value.get("data")
        if not isinstance(array, np.ndarray):
            raise SerializationError("波形のdataはNumPy配列が必要です")
        manifest = {key: item for key, item in value.items() if key != "data"}
        return dump_archive(cast(ArrayValue, array), self._dump_options, manifest)

    def loads(self, serialized: bytes) -> dict[str, Any]:
        """ 圧縮状態をNPZ自身から判断し、版とメタを配列へ再結合する。
        """
        array, manifest = load_archive(serialized, with_manifest=True)
        version = manifest.get(self._version_field)
        if type(version) is not int or version < 1 or "data" in manifest or not isinstance(manifest.get("metadata"), dict):
            raise SerializationError("メタ付き波形の版またはmanifestの構造が不正です")
        return {**manifest, "data": array}
