""" 社内側のヘッダー解析を注入し、独自バイナリを波形配列へ復元する。
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from contextlib import ExitStack
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any, BinaryIO, Literal, cast

import numpy as np
from numpy.typing import NDArray

from DataManager.errors import ConfigurationError, SerializationError
from DataManager.waveform_models import WaveformDocument, WaveformModelCodec
from DataManager.file_io import CommitGuard, lock_file, resolve_file_path, validate_lock_timeout, write_file_atomically

WaveformArray = NDArray[np.int16 | np.uint16]


@dataclass(frozen=True)
class WaveformHeader:
    """ 利用側のヘッダー解析が返す、正規化した項目と復号後のデータ開始位置。
    """

    values: Mapping[str, Any]
    data_offset: int


HeaderReader = Callable[[BinaryIO], WaveformHeader]
Decryptor = Callable[[BinaryIO], BinaryIO]
HeaderWriter = Callable[[Mapping[str, Any], bytes], bytes]
Encryptor = Callable[[bytes], bytes]


@dataclass(frozen=True)
class WaveformOptions:
    """ 波形の解析・復号の設定。境界の内部仕様はheader_reader側へ閉じ込める。
    """

    header_reader: HeaderReader | None = None
    endianness: Literal["little", "big"] | None = None
    signed: bool | None = None
    channel_source: Literal["auto", "list", "mask"] = "auto"
    decrypt: Literal["auto", "none", "shn"] | Decryptor = "auto"
    decryptor: Decryptor | None = None
    header_writer: HeaderWriter | None = None
    encryptor: Encryptor | None = None


class WaveformFormatError(SerializationError):
    """ ヘッダー項目、開始位置、サンプル幅、データ長の不整合。
    """


class WaveformDecryptError(SerializationError):
    """ 復号ハンドラの不足、失敗、復号後ストリームの不整合。
    """


def _parse_integer(
    value: object,
    field_name: str,
) -> int:
    """ ヘッダーの整数値を解釈し、浮動小数の切り捨てやboolの混入を拒否する。
    """
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise WaveformFormatError(f"{field_name}は整数で指定してください")
    try:
        if isinstance(value, str) and value.lower().startswith(("0x", "0b")):
            return int(value, 0)
        return int(value)
    except ValueError as error:
        raise WaveformFormatError(f"{field_name}は整数で指定してください: {value!r}") from error


class BinaryWaveformSerializer:
    """ ヘッダー解析・生成を外部へ委譲し、独自波形を配列と相互変換するSerializer。

    V0のversion / metadata / data / retained_valuesを直接読み書きする。
    開始位置を推測しない。社内の解析関数は、汎用項目と開始位置だけを返せばよい。
    入力ストリームの寿命は操作単位で管理し、返す配列はストリームから独立させる。
    """

    def __init__(self,
        *,
        options: WaveformOptions | None = None,
        version_field: str = "version",
    ):
        """ 正式なV0文法のハンドラと、文書上の版キーを固定する。
        """
        if not version_field.strip() or version_field in {"metadata", "data", "retained_values"}:
            raise ConfigurationError("version_fieldには文書項目と異なる非空の名前が必要です")
        self._options = options or WaveformOptions()
        self._version_field = version_field

    def _prepare_stream(self,
        source: BinaryIO,
        path: Path,
        resources: ExitStack,
    ) -> BinaryIO:
        """ 復号後の、seek可能なストリームを選ぶ。
        """
        decrypt = self._options.decrypt
        if decrypt == "auto":
            decrypt = "shn" if path.suffix.lower() == ".shn" else "none"
        if decrypt == "none":
            return source

        # 暗号化と決まった入力だけを外部ハンドラへ渡し、復号できない場合は生のバイナリとして読み進めない。
        decryptor = decrypt if callable(decrypt) else self._options.decryptor
        if decryptor is None:
            raise WaveformDecryptError("復号が必要ですがdecryptorが指定されていません")

        try:
            decrypted_stream = decryptor(source)
            # 別のストリームを受け取った場合も、この操作の終了時に解放する。
            if decrypted_stream is not source:
                resources.callback(decrypted_stream.close)
            if not decrypted_stream.seekable():
                raise WaveformDecryptError("復号後のストリームはseek可能である必要があります")
            decrypted_stream.seek(0)
            return decrypted_stream
        except WaveformDecryptError:
            raise
        except Exception as error:
            raise WaveformDecryptError(f"復号処理に失敗しました: {error}") from error

    def _read_header(self,
        stream: BinaryIO,
    ) -> WaveformHeader:
        """ 外部解析の結果を受け取り、開始位置の基本条件を確認する。
        """
        header_reader = self._options.header_reader
        if header_reader is None:
            raise ConfigurationError("正式な境界を求めるheader_readerを指定してください")

        # 社内固有の項目名や位置の計算方法は、このコールバックから持ち出さない。
        # 先頭へ戻して正式なヘッダ読取を呼び、返された本体位置を共通の検証へ通す。
        stream.seek(0)
        try:
            parsed_header = header_reader(stream)
        except Exception as error:
            raise WaveformFormatError(f"ヘッダー解析に失敗しました: {error}") from error

        return self._validate_header_result(parsed_header)

    def _validate_header_result(self,
        result: object,
    ) -> WaveformHeader:
        """ 外部処理の返却値を確認し、ライブラリ側で扱えるヘッダーへ揃える。
        """
        if not isinstance(result, WaveformHeader):
            raise WaveformFormatError("header_readerはWaveformHeaderを返してください")
        if type(result.data_offset) is not int or result.data_offset < 0:
            raise WaveformFormatError("data_offsetは0以上の整数で指定してください")

        # 外部関数の注釈だけを信用せず、実際の構造を確認してから項目を参照する。
        header_values = cast(object, result.values)
        if not isinstance(header_values, Mapping):
            raise WaveformFormatError("WaveformHeader.valuesはマッピングで指定してください")

        normalized_values: dict[str, Any] = {}
        for field_name, field_value in cast(Mapping[object, Any], header_values).items():
            if not isinstance(field_name, str):
                raise WaveformFormatError("WaveformHeader.valuesのキーはstrで指定してください")
            normalized_values[field_name] = field_value

        return WaveformHeader(values=normalized_values, data_offset=result.data_offset)

    def _read_channels(self,
        header: Mapping[str, Any],
        *,
        source: Literal["auto", "list", "mask"] | None = None,
    ) -> list[int]:
        """ チャネルの指定方法を選び、重複のない順序付き一覧へ戻す。
        """
        # 明示された一覧かマスクを共通のチャネル順へ直し、後段の配列shapeと対応させる。
        source = source or self._options.channel_source
        if source in ("auto", "list") and "channels" in header:
            channel_values = header["channels"]
            if isinstance(channel_values, str):
                channel_values = [part.strip() for part in channel_values.split(",")]
            if not isinstance(channel_values, (list, tuple)):
                raise WaveformFormatError("channelsは整数の一覧またはカンマ区切り文字列です")
            channels = [
                _parse_integer(value, "channels")
                for value in cast(list[object] | tuple[object, ...], channel_values)
            ]
        elif source in ("auto", "mask") and "channel_mask" in header:
            channel_mask = _parse_integer(header["channel_mask"], "channel_mask")
            if channel_mask <= 0:
                raise WaveformFormatError("channel_maskは正の整数で指定してください")
            channels = [index for index in range(channel_mask.bit_length()) if channel_mask & (1 << index)]
        else:
            raise WaveformFormatError("channelsまたはchannel_maskが必要です")

        if not channels or len(channels) != len(set(channels)) or any(value < 0 for value in channels):
            raise WaveformFormatError("チャネルは重複のない0以上の整数を1個以上指定してください")
        return channels

    def _read_array(self,
        stream: BinaryIO,
        header: WaveformHeader,
        *,
        first_sample_only: bool,
    ) -> tuple[WaveformArray, list[int], dict[str, Any]]:
        """ 正規化した項目を確認し、必要なデータだけを読み出す。
        """
        # ヘッダと明示オプションから、サンプルの幅・符号・バイト順を確定する。
        header_values = dict(header.values)
        channels = self._read_channels(header_values)
        endianness = self._options.endianness or header_values.get("endianness", "little")
        signed = self._options.signed if self._options.signed is not None else header_values.get("signed", True)
        if endianness not in ("little", "big") or type(signed) is not bool:
            raise WaveformFormatError("endiannessはlittle/big、signedはboolで指定してください")

        samples_hint = None
        if "samples" in header_values:
            samples_hint = _parse_integer(header_values["samples"], "samples")
            if samples_hint < 0:
                raise WaveformFormatError("samplesは0以上で指定してください")

        # 1サンプルはチャネルごとのshort型(x, y)。peekでは本体全体を読まない。
        bytes_per_sample = len(channels) * 4
        if not first_sample_only:
            stream.seek(0, 2)
            if header.data_offset > stream.tell():
                raise WaveformFormatError("data_offsetがファイル末尾より後になっています")
        stream.seek(header.data_offset)
        data_bytes = stream.read(bytes_per_sample) if first_sample_only else stream.read()

        if first_sample_only:
            if samples_hint == 0 or len(data_bytes) != bytes_per_sample:
                raise WaveformFormatError("データ部が1サンプルに満たない長さです")
            sample_count = 1
        else:
            if len(data_bytes) % bytes_per_sample:
                raise WaveformFormatError("データ長がサンプル幅で割り切れません")
            sample_count = len(data_bytes) // bytes_per_sample
            if samples_hint is not None and sample_count != samples_hint:
                raise WaveformFormatError("samplesの指定と実際のデータ長が一致しません")
            if sample_count == 0 and samples_hint != 0:
                raise WaveformFormatError("データ部が空です")

        # 長さの整合が取れた本体だけを、サンプル×チャネル×(x,y)の配列へ戻す。
        prefix = "<" if endianness == "little" else ">"
        data_type = np.dtype(prefix + ("i2" if signed else "u2"))
        array = np.frombuffer(data_bytes, dtype=data_type).reshape(sample_count, len(channels), 2)
        normalized_header = {**header_values, "endianness": endianness, "signed": signed}

        # frombufferの参照元が閉じても利用でき、呼び出し元が安全に編集できる配列を返す。
        return cast(WaveformArray, array.copy()), channels, normalized_header

    def dumps(self,
        value: dict[str, Any],
    ) -> bytes:
        """ V0文書を16bit本体へ戻し、正式な生成関数のヘッダと結合する。
        """
        if type(value.get(self._version_field)) is not int or value[self._version_field] != 0:
            raise WaveformFormatError("独自バイナリはV0専用です。出力前にV0へcastしてください")
        expected = {self._version_field, "metadata", "data", "retained_values"}
        if set(value) - expected:
            raise WaveformFormatError("追加項目はmetadataまたはretained_valuesへ入れてください")
        metadata = value.get("metadata")
        array = value.get("data")
        retained = value.get("retained_values", {})
        if not isinstance(metadata, dict) or not isinstance(array, np.ndarray) or not isinstance(retained, dict):
            raise WaveformFormatError("V0文書にはmetadataのdict、dataの配列、retained_valuesのdictが必要です")
        if retained:
            raise WaveformFormatError("V0の維持項目はdowncastでヘッダへ明示的に移してください")
        header = dict(cast(dict[str, Any], metadata))
        array = cast(NDArray[Any], array)
        writer = self._options.header_writer
        if writer is None:
            raise ConfigurationError("正式なヘッダを生成するheader_writerを指定してください")

        # 値を丸めたり桁あふれさせず、旧形式へ保存できる配列か確認する。
        # 共通文書ではchannelsが正本。mask形式へ書く場合も、この順序から再生成する。
        channels = self._read_channels(header, source="list" if "channels" in header else None)
        if array.ndim != 3 or array.shape[1] != len(channels) or array.shape[2] != 2:
            raise WaveformFormatError("波形は(samples, channels, 2)の配列が必要です")
        endianness = self._options.endianness or header.get("endianness", "little")
        signed = self._options.signed if self._options.signed is not None else header.get("signed", True)
        if endianness not in ("little", "big") or type(signed) is not bool:
            raise WaveformFormatError("endiannessはlittle/big、signedはboolで指定してください")
        limits = np.iinfo(np.int16 if signed else np.uint16)
        if array.dtype.kind not in "iu" or (array.size and (int(array.min()) < limits.min or int(array.max()) > limits.max)):
            raise WaveformFormatError("旧波形へ出力する値は16bit範囲内の整数に明示変換してください")

        # 実際の配列から件数と順序を記録し、指定のバイト順で本体を作る。
        header.update(channels=channels, samples=array.shape[0], endianness=endianness, signed=signed)
        if "channel_mask" in header or self._options.channel_source == "mask":
            header["channel_mask"] = sum(1 << channel for channel in channels)
        dtype = np.dtype(("<" if endianness == "little" else ">") + ("i2" if signed else "u2"))
        body = array.astype(dtype, copy=False).tobytes(order="C")
        try:
            header_bytes = writer(header, body)
        except Exception as error:
            raise WaveformFormatError(f"ヘッダ生成に失敗しました: {error}") from error
        if not isinstance(cast(object, header_bytes), bytes):
            raise WaveformFormatError("header_writerはbytesを返してください")
        serialized = header_bytes + body

        # 読取関数もある場合は、境界・チャネル・件数を生成結果と照合する。
        if self._options.header_reader is not None:
            parsed = self._read_header(BytesIO(serialized))
            if parsed.data_offset != len(header_bytes) or self._read_channels(parsed.values) != channels:
                raise WaveformFormatError("生成ヘッダの境界またはチャネル順序が配列と一致しません")
            if "samples" in parsed.values and _parse_integer(parsed.values["samples"], "samples") != array.shape[0]:
                raise WaveformFormatError("生成ヘッダのサンプル数が配列と一致しません")
            for name, expected in (("endianness", endianness), ("signed", signed)):
                if name in parsed.values and parsed.values[name] != expected:
                    raise WaveformFormatError(f"生成ヘッダの{name}が配列の出力設定と一致しません")

        if self._options.encryptor is not None:
            try:
                serialized = self._options.encryptor(serialized)
            except Exception as error:
                raise WaveformFormatError(f"暗号化に失敗しました: {error}") from error
            if not isinstance(cast(object, serialized), bytes):
                raise WaveformFormatError("encryptorはbytesを返してください")
        return serialized

    def _load_from_stream(self,
        source: BinaryIO,
        path: Path,
    ) -> dict[str, Any]:
        """ 復号資源を解放し、ストリームから独立したV0文書を返す。
        """
        # 復号・ヘッダ解析・本体復元を同じ資源管理の中で完了させる。
        with ExitStack() as resources:
            # 必要なら復号し、ヘッダを読み取ってから波形本体を配列へ戻す。
            stream = self._prepare_stream(source, path, resources)
            header = self._read_header(stream)
            array, channels, header_values = self._read_array(stream, header, first_sample_only=False)
            # V0とHDF5を同じ文書構造へ揃え、その後の版変換に独自の型を持ち込まない。
            return {
                self._version_field: 0,
                "metadata": {**header_values, "channels": channels},
                "data": array,
                "retained_values": {},
            }

    def load_file(self,
        path: str | Path,
    ) -> dict[str, Any]:
        """ ファイルから、ヘッダーと全サンプルを復元する。
        """
        resolved_path = Path(path).resolve()
        with resolved_path.open("rb") as source:
            return self._load_from_stream(source, resolved_path)

    def loads(self,
        serialized: bytes,
    ) -> dict[str, Any]:
        """ メモリ上のバイト列から、ヘッダーと全サンプルを復元する。
        """
        with BytesIO(serialized) as source:
            return self._load_from_stream(source, Path("<memory>"))

    def peek_first_sample(self,
        path: str | Path,
    ) -> WaveformArray:
        """ 全サンプルを読み込まず、先頭1サンプルだけを独立した配列で返す。
        """
        resolved_path = Path(path).resolve()
        with resolved_path.open("rb") as source, ExitStack() as resources:
            stream = self._prepare_stream(source, resolved_path, resources)
            header = self._read_header(stream)
            array, _, _ = self._read_array(stream, header, first_sample_only=True)
            return array


class WaveformRepository:
    """ V0をWaveformDocumentで読み書きし、peekは配列を返す。排他とパスも担当する。
    """

    def __init__(self,
        *,
        base_directory: Path,
        options: WaveformOptions | None = None,
        lock_timeout_seconds: float = 10,
        commit_guard: CommitGuard | None = None,
        version_field: str = "version",
    ):
        validate_lock_timeout(lock_timeout_seconds)
        self._base_directory = base_directory.resolve()
        self._options = options or WaveformOptions()
        self._version_field = version_field
        self._codec = WaveformModelCodec[dict[str, Any]](
            metadata_model=dict,
            version_field=version_field,
            current_version=0,
        )
        self._lock_timeout_seconds = lock_timeout_seconds
        self._commit_guard = commit_guard

    def load(self,
        path: str | Path,
        *,
        options: WaveformOptions | None = None,
    ) -> WaveformDocument[dict[str, Any]]:
        """ ロック中に波形ファイル全体を復元する。
        """
        # 対象パスと読取設定を確定し、この操作で使うSerializerを用意する。
        target_path = resolve_file_path(self._base_directory, path)
        serializer = BinaryWaveformSerializer(options=options or self._options, version_field=self._version_field)

        with lock_file(target_path, timeout_seconds=self._lock_timeout_seconds, read_only=True):
            return self._codec.decode(serializer.load_file(target_path))

    def save(self,
        path: str | Path,
        value: WaveformDocument[dict[str, Any]],
        *,
        overwrite: bool = False,
        options: WaveformOptions | None = None,
    ):
        """ 書込ハンドラで波形全体を生成し、保存先をアトミックに置換する。
        """
        target = resolve_file_path(self._base_directory, path)
        selected = options or self._options
        if target.suffix.lower() == ".shn" and selected.encryptor is None:
            raise ConfigurationError(".shnへの保存にはencryptorを指定してください")
        # 通常保存も版付き保存も、codecの後は同じV0 Serializerへ渡す。
        serialized = BinaryWaveformSerializer(options=selected, version_field=self._version_field).dumps(
            self._codec.encode(value),
        )
        with lock_file(target, timeout_seconds=self._lock_timeout_seconds):
            if target.exists() and not overwrite:
                raise FileExistsError(target)
            write_file_atomically(target, serialized, commit_guard=self._commit_guard)

    def peek(self,
        path: str | Path,
        *,
        options: WaveformOptions | None = None,
    ) -> WaveformArray:
        """ ロック中に先頭1サンプルを読み、全件読み込みより軽いプレビューを返す。
        """
        # 対象パスと読取設定を確定し、この操作で使うSerializerを用意する。
        target_path = resolve_file_path(self._base_directory, path)
        serializer = BinaryWaveformSerializer(options=options or self._options, version_field=self._version_field)

        with lock_file(target_path, timeout_seconds=self._lock_timeout_seconds, read_only=True):
            return serializer.peek_first_sample(target_path)
