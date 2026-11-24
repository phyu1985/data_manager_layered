""" 圧縮配列とV0/V1波形の相互変換。V0ヘッダは実仕様ではない架空形式。
"""
import argparse
from io import BytesIO
import json
from pathlib import Path
from typing import Any, BinaryIO, Mapping
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

import numpy as np
from pydantic import BaseModel

from DataManager import (
    ArrayDumpOptions, BinaryRepository, BinaryWaveformSerializer,
    NpzArraySerializer, Hdf5DumpOptions, Hdf5WaveformSerializer, SerializationError, VersionConverter,
    VersionedWaveformRepository, WaveformDocument, WaveformHeader, WaveformModelCodec,
    WaveformOptions, WaveformRepository,
)
from examples._output import example_output


class Meta(BaseModel):
    sample_rate_hz: float
    channels: list[int]
    endianness: str
    signed: bool


def read_header(stream: BinaryIO) -> WaveformHeader:
    """ 架空の4byte長＋JSONヘッダから、正式に定めた境界を返す例。
    """
    # 先頭4byteの長さに従ってヘッダだけを読み、バイナリ本体の開始位置を確定する。
    length = int.from_bytes(stream.read(4), "little")
    header = json.loads(stream.read(length).decode("utf-8"))
    return WaveformHeader(values=header, data_offset=4 + length)


def write_header(header: Mapping[str, Any], body: bytes) -> bytes:
    """ 架空ヘッダを生成する。実運用では社内の正式な処理へ差し替える。
    """
    text = json.dumps({**header, "data_bytes": len(body)}, ensure_ascii=False).encode("utf-8")
    return len(text).to_bytes(4, "little") + text


def upcast(value: dict[str, Any]) -> dict[str, Any]:
    """ V0ヘッダを現在Metaへ移し、旧版へ戻す値を分けて保持する。
    """
    old = value["metadata"]
    return {
        **value,
        "metadata": {
            "sample_rate_hz": old["sample_rate"],
            "channels": old["channels"],
            "endianness": old["endianness"],
            "signed": old["signed"],
        },
        "retained_values": {"legacy_header": dict(old)},
    }


def downcast(value: dict[str, Any]) -> dict[str, Any]:
    """ 現在MetaをV0ヘッダへ戻す。配列の丸めは暗黙には行わない。
    """
    meta = value["metadata"]
    return {
        **value,
        "metadata": {
            **value["retained_values"].get("legacy_header", {}),
            "sample_rate": meta["sample_rate_hz"],
            "channels": meta["channels"],
            "endianness": meta["endianness"],
            "signed": meta["signed"],
        },
        "retained_values": {},
    }


def sample_array_compression(directory: Path):
    """ 書込設定を切り替え、どちらの読取設定でも同じ配列へ復元する。
    """
    directory.mkdir(parents=True)
    array = np.zeros((4096, 8), dtype=np.float32)
    array[0, 0] = 1.5

    # 保存設定だけを切り替える。読取時はNPZ自身の圧縮情報を使い、設定を合わせ直さない。
    plain = NpzArraySerializer(dump_options=ArrayDumpOptions(compression="none"))
    compressed = NpzArraySerializer(dump_options=ArrayDumpOptions(compression="deflate", compression_level=9))
    raw = plain.dumps(array)
    packed = compressed.dumps(array)
    assert len(packed) < len(raw)
    np.testing.assert_array_equal(plain.loads(packed), array)
    np.testing.assert_array_equal(compressed.loads(raw), array)
    with ZipFile(BytesIO(raw)) as archive:
        assert archive.getinfo("data.npy").compress_type == ZIP_STORED
    with ZipFile(BytesIO(packed)) as archive:
        assert archive.getinfo("data.npy").compress_type == ZIP_DEFLATED

    # バイト列の変換が確認できたらBinaryRepositoryへ接続し、ファイルI/Oと排他を任せる。
    repository = BinaryRepository(base_directory=directory, serializers_by_extension={".npz": compressed})
    repository.save("signal.npz", array)
    np.testing.assert_array_equal(repository.load("signal.npz"), array)

    # 任意オブジェクトを含む配列は拒否する。pickleなどへ暗黙に切り替えない。
    try:
        compressed.dumps(np.array([object()], dtype=object))
    except SerializationError:
        pass
    else:
        raise AssertionError("object配列を暗黙に保存してはいけません")


def sample_versioned_waveforms(directory: Path):
    """ V0→型付きV1→圧縮保存→V0別名保存を、同じRepositoryで実行する。
    """
    directory.mkdir(parents=True)
    options = WaveformOptions(header_reader=read_header, header_writer=write_header)
    legacy = BinaryWaveformSerializer(options=options)
    data = np.arange(24, dtype=np.int16).reshape(6, 2, 2)
    original: dict[str, Any] = {
        "version": 0,
        "metadata": {"sample_rate": 1000, "channels": [2, 5], "note": "keep"},
        "data": data,
        "retained_values": {},
    }
    source = directory / "source.bin"
    source_bytes = legacy.dumps(original)
    source.write_bytes(source_bytes)
    np.testing.assert_array_equal(legacy.loads(source_bytes)["data"], data)

    # 拡張子でV0バイナリとV1 HDF5を選ぶ。ヘッダの意味の変更は後段のcastへ任せる。
    raw = BinaryRepository[dict[str, Any]](
        base_directory=directory,
        serializers_by_extension={
            ".bin": BinaryWaveformSerializer(options=options),
            ".h5": Hdf5WaveformSerializer(),
        },
    )

    # メタだけを現在型へ変換する経路を登録し、大きな波形配列をJSONへ変換しない。
    converter = VersionConverter(current_version=1, upcasts={0: upcast}, downcasts={1: downcast})
    repository = VersionedWaveformRepository(
        repository=raw,
        converter=converter,
        codec=WaveformModelCodec(metadata_model=Meta, version_field="version", current_version=1),
    )
    document = repository.load("source.bin")
    automatic = VersionedWaveformRepository.for_model(repository=raw, converter=converter, model=Meta)
    assert automatic.load("source.bin").metadata == document.metadata
    assert document.metadata == Meta(sample_rate_hz=1000, channels=[2, 5], endianness="little", signed=True)
    repository.save("current.h5", document)
    restored = repository.load("current.h5")
    np.testing.assert_array_equal(restored.data, data)
    assert restored.metadata == document.metadata
    repository.for_version(0).save("export.bin", restored)
    exported = repository.load("export.bin")
    np.testing.assert_array_equal(exported.data, data)
    assert exported.metadata == document.metadata
    assert legacy.load_file(directory / "export.bin")["metadata"]["note"] == "keep"
    assert source.read_bytes() == source_bytes

    fractional = WaveformDocument(
        metadata=restored.metadata,
        data=restored.data.astype(float) + 0.5,
        retained_values=restored.retained_values,
    )
    try:
        repository.for_version(0).save("invalid.bin", fractional)
    except SerializationError:
        pass
    else:
        raise AssertionError("旧版出力で浮動小数を暗黙に丸めてはいけません")
    assert not (directory / "invalid.bin").exists()

    def illegal_downcast(value: dict[str, Any]) -> dict[str, Any]:
        value["data"][0, 0, 0] = 999
        return value

    protected = VersionedWaveformRepository.for_model(
        repository=raw,
        model=Meta,
        converter=VersionConverter(current_version=1, upcasts={0: upcast}, downcasts={1: illegal_downcast}),
    )
    original_array = restored.data.copy()
    try:
        protected.for_version(0).save("invalid_cast.bin", restored)
    except SerializationError:
        pass
    else:
        raise AssertionError("保存時のcastは呼出元の配列へ直接書き込めません")
    np.testing.assert_array_equal(restored.data, original_array)
    assert restored.data.flags.writeable and not (directory / "invalid_cast.bin").exists()


def sample_hdf5_compression():
    """ 圧縮の有無、空配列、バイト順を、追加の保存ファイルなしで確認する。
    """
    # 圧縮あり・なしで同じ配列を往復し、保存サイズだけが変わることを比較する。
    plain = Hdf5WaveformSerializer(dump_options=Hdf5DumpOptions(compression="none"))
    compressed = Hdf5WaveformSerializer()
    array = np.zeros((4096, 4, 2), dtype=np.float32)
    value = {"version": 1, "metadata": {"name": "波形"}, "data": array, "retained_values": {"old": 1}}
    raw = plain.dumps(value)
    packed = compressed.dumps(value)
    assert len(packed) < len(raw)
    np.testing.assert_array_equal(plain.loads(packed)["data"], array)
    np.testing.assert_array_equal(compressed.loads(raw)["data"], array)

    # 空配列とスカラーでもshape・dtype・編集可能性を維持することを確認する。
    for data in (np.zeros((0, 2, 2), dtype=np.int16), np.array(4, dtype=">i2")):
        restored = compressed.loads(compressed.dumps({**value, "data": data}))
        assert restored["data"].shape == data.shape and restored["data"].dtype == data.dtype
        assert restored["data"].flags.writeable


def sample_binary_options(directory: Path):
    """ 符号・バイト順・空配列を確認し、入力の暗黙変換を避ける。
    """
    directory.mkdir(parents=True)

    # 符号とバイト順の組合せを変えて往復する。値が同じでもバイナリの解釈を暗黙には決めない。
    for signed, dtype in ((True, np.int16), (False, np.uint16)):
        for endianness in ("little", "big"):
            array = np.array([0, 1, 2, 3], dtype=dtype).reshape(1, 2, 2)
            serializer = BinaryWaveformSerializer(
                options=WaveformOptions(
                    header_reader=read_header,
                    header_writer=write_header,
                    signed=signed,
                    endianness=endianness,
                ),
            )
            value: dict[str, Any] = {
                "version": 0,
                "metadata": {"channels": [1, 3]},
                "data": array,
                "retained_values": {},
            }
            np.testing.assert_array_equal(serializer.loads(serializer.dumps(value))["data"], array)
            empty = {**value, "data": np.zeros((0, 2, 2), dtype=dtype)}
            assert serializer.loads(serializer.dumps(empty))["data"].shape == (0, 2, 2)


def sample_injected_encryption(directory: Path):
    """ 復号・暗号化ハンドラの接続を架空のXORで確認する。実運用の暗号方式ではない。
    """
    directory.mkdir(parents=True)

    def transform(value: bytes) -> bytes:
        return bytes(item ^ 79 for item in value)

    def decrypt(stream: BinaryIO) -> BinaryIO:
        return BytesIO(transform(stream.read()))

    # XORはハンドラの接続を確かめる架空例。実運用では既存の正式な暗号・復号処理を注入する。
    options = WaveformOptions(
        header_reader=read_header,
        header_writer=write_header,
        decryptor=decrypt,
        encryptor=transform,
    )
    value = WaveformDocument(
        metadata={"channels": [1, 3]},
        data=np.arange(4, dtype=np.int16).reshape(1, 2, 2),
    )
    repository = WaveformRepository(base_directory=directory, options=options)

    # 保存・全読込・先頭サンプル読取で、注入した処理と配列の復元が共通に働くことを確認する。
    repository.save("encrypted.shn", value)
    np.testing.assert_array_equal(repository.load("encrypted.shn").data, value.data)
    np.testing.assert_array_equal(repository.peek("encrypted.shn"), value.data)


def run(directory: Path):
    directory.mkdir(parents=True, exist_ok=False)
    sample_array_compression(directory / "array")
    sample_hdf5_compression()
    sample_versioned_waveforms(directory / "waveform")
    sample_binary_options(directory / "binary_options")
    sample_injected_encryption(directory / "encryption")
    print("Array / waveform examples:", directory.resolve())


def main():
    parser = argparse.ArgumentParser(description="圧縮配列と版付き波形")
    parser.add_argument("output", type=Path, nargs="?", help="結果を残す出力先")
    with example_output(parser.parse_args().output) as directory:
        run(directory)


if __name__ == "__main__":
    main()
