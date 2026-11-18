""" バイト列Serializerを使うファイル入出力。配列や波形の中身は解釈しない。
"""
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import BinaryIO, Generic, Protocol, TypeVar, cast, runtime_checkable

from DataManager.errors import ConfigurationError
from DataManager.file_io import CommitGuard, lock_file, resolve_file_path, validate_lock_timeout, write_file_atomically

Value = TypeVar("Value")
ReadValue = TypeVar("ReadValue", covariant=True)
WriteValue = TypeVar("WriteValue", contravariant=True)


class BinarySerializer(Protocol[Value]):
    """ 値とバイト列を相互変換する契約。
    """

    def dumps(self,
        value: Value,
        /,
    ) -> bytes:
        ...

    def loads(self,
        serialized: bytes,
        /,
    ) -> Value:
        ...


@runtime_checkable
class FileBinaryReader(Protocol[ReadValue]):
    """ ファイル名を必要とする復号など、直接ファイルから読む追加契約。
    """

    def load_file(self,
        path: Path,
        /,
    ) -> ReadValue:
        ...


@runtime_checkable
class StreamBinaryWriter(Protocol[WriteValue]):
    """ 一時ファイルへ直接変換し、完成ファイル全体のbytes化を省く追加契約。
    """

    def dump_to(self,
        stream: BinaryIO,
        value: WriteValue,
        /,
    ):
        ...


class BinaryRepository(Generic[Value]):
    """ パス・排他・アトミック保存を担い、バイナリ形式の解釈をSerializerへ渡す。
    """

    def __init__(self,
        *,
        base_directory: Path,
        serializers_by_extension: Mapping[str, BinarySerializer[Value]],
        lock_timeout_seconds: float = 10,
        commit_guard: CommitGuard | None = None,
    ):
        validate_lock_timeout(lock_timeout_seconds)
        self._directory = base_directory.resolve()
        self._serializers = dict(serializers_by_extension)
        self._timeout = lock_timeout_seconds
        self._commit_guard = commit_guard

    def _resolve(self,
        path: str | Path,
    ) -> tuple[Path, BinarySerializer[Value]]:
        """ 保存先と、拡張子に対応する変換担当を確定する。
        """
        target = resolve_file_path(self._directory, path)
        serializer = self._serializers.get(target.suffix.lower())
        if serializer is None:
            raise ConfigurationError(f"未対応の拡張子です: {target.suffix}")
        return target, serializer

    def load(self,
        path: str | Path,
    ) -> Value:
        """ ファイルを読み、Serializerで値へ復元する。
        """
        target, serializer = self._resolve(path)

        # 直接読取に対応する形式はパスを渡し、それ以外はロック下で読み取ったbytesを復元に使う。
        with lock_file(target, timeout_seconds=self._timeout, read_only=True):
            # 復号に拡張子が必要な形式は、パスを失わず読取担当へ渡す。
            if isinstance(serializer, FileBinaryReader):
                return cast(FileBinaryReader[Value], serializer).load_file(target)
            serialized = target.read_bytes()
        return serializer.loads(serialized)

    def save(self,
        path: str | Path,
        value: Value,
        *,
        overwrite: bool = False,
    ):
        """ 一時ファイルへの変換完了後に、保存先を一括で置換する。
        """
        target, serializer = self._resolve(path)
        # 直接書込に対応する形式は、一時ファイルを使ってメモリの二重保持を避ける。
        writer = cast(StreamBinaryWriter[Value], serializer) if isinstance(serializer, StreamBinaryWriter) else None
        serialized = None if writer is not None else serializer.dumps(value)

        # 上書き可否をロック下で確認し、完成した一時ファイルだけを保存先へ置き換える。
        with lock_file(target, timeout_seconds=self._timeout):
            if target.exists() and not overwrite:
                raise FileExistsError(f"上書きは明示的な許可が必要です: {target}")
            if writer is not None:
                write_file_atomically(target, lambda stream: writer.dump_to(stream, value), commit_guard=self._commit_guard)
            else:
                assert serialized is not None
                write_file_atomically(target, serialized, commit_guard=self._commit_guard)
