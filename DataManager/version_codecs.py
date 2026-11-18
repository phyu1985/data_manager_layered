""" 版変換前後の辞書と現在の値をつなぐ契約。ファイル操作とcastは担当しない。
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any, Generic, Protocol, TypeVar

from DataManager.documents import MetadataValue, RowsDocument
from DataManager.errors import ConfigurationError
from DataManager.model_conversion import ModelBinding, ModelValue

Value = TypeVar("Value")
DictionaryValue = dict[str, Any]


class VersionCodec(Protocol[Value]):
    """ 現在版の辞書とアプリ側の値を、decode / encodeで相互変換する。
    """

    def decode(self,
        value: DictionaryValue,
        /,
    ) -> Value:
        ...

    def encode(self,
        value: Value,
        /,
    ) -> DictionaryValue:
        ...


class RowsCodec(Protocol[MetadataValue, ModelValue]):
    """ 文書の変換に加え、行だけを保存するときのメタ復元と固定型名を提供する。
    """

    @property
    def model_names(self) -> tuple[str, ...] | None:
        ...

    def decode(self,
        value: DictionaryValue,
        /,
    ) -> RowsDocument[MetadataValue, ModelValue]:
        ...

    def encode(self,
        value: RowsDocument[MetadataValue, ModelValue],
        /,
    ) -> DictionaryValue:
        ...

    def decode_metadata(self,
        value: DictionaryValue,
        /,
    ) -> MetadataValue:
        ...


def restore_metadata(
    binding: ModelBinding[MetadataValue] | None,
    value: DictionaryValue,
    defaults: Mapping[str, Any],
) -> MetadataValue:
    """ 現在版の管理項目を補い、メタ自身のモデルで必須項目と既定値を検証する。
    """
    if binding is None:
        raise ConfigurationError("メタの復元にはcodecのmetadata_modelを指定してください")

    # モデルの既定値は複製しない。ここで補うのは構成済みの版キーだけ。
    return binding.restore_value({**value, **defaults})


class FunctionCodec(Generic[Value]):
    """ 既存の復元・辞書化関数を、ObjectとRowsで共通のcodec契約へ接続する。
    """

    def __init__(self,
        *,
        decode_current: Callable[[DictionaryValue], Value],
        encode_current: Callable[[Value], DictionaryValue],
    ):
        self._decode = decode_current
        self._encode = encode_current

    def decode(self,
        value: DictionaryValue,
    ) -> Value:
        """ 現在版へ変換済みの辞書を、指定の関数で復元する。
        """
        return self._decode(value)

    def encode(self,
        value: Value,
    ) -> DictionaryValue:
        """ 現在の値を、指定の関数で保存辞書へ戻す。
        """
        return self._encode(value)


class RowsFunctionCodec(Generic[MetadataValue, ModelValue]):
    """ 既存の文書変換関数へ、メタ単独の復元を組み合わせる。

    文書全体を扱うdecodeを空行で呼ばず、メタと行数が関連する関数もそのまま使う。
    """

    def __init__(self,
        *,
        decode_current: Callable[[DictionaryValue], RowsDocument[MetadataValue, ModelValue]],
        encode_current: Callable[[RowsDocument[MetadataValue, ModelValue]], DictionaryValue],
        metadata_model: type[MetadataValue] | None = None,
        metadata_defaults: Mapping[str, Any] | None = None,
        model_names: Sequence[str] | None = None,
    ):
        self._document = FunctionCodec(decode_current=decode_current, encode_current=encode_current)
        self._metadata = ModelBinding(metadata_model) if metadata_model is not None else None
        self._metadata_defaults = dict(metadata_defaults or {})
        self._model_names = tuple(model_names) if model_names is not None else None

    @property
    def model_names(self) -> tuple[str, ...] | None:
        """ 明示された固定名を返す。Noneなら元のSerializerの照合設定を保つ。
        """
        return self._model_names

    def decode_metadata(self,
        value: DictionaryValue,
    ) -> MetadataValue:
        """ メタの辞書だけを検証し、現在のモデルへ復元する。
        """
        return restore_metadata(self._metadata, value, self._metadata_defaults)

    def decode(self,
        value: DictionaryValue,
    ) -> RowsDocument[MetadataValue, ModelValue]:
        """ メタと行の揃った文書全体を、既存の関数へ渡す。
        """
        return self._document.decode(value)

    def encode(self,
        value: RowsDocument[MetadataValue, ModelValue],
    ) -> DictionaryValue:
        """ 指定がある場合だけメタを正規化し、既存の関数で文書を辞書化する。
        """
        # メタ型の指定がなければ、独自codecが扱う文書をそのまま委譲する。
        if self._metadata is not None:
            metadata = ModelBinding(type(value.metadata)).to_dict(value.metadata, by_alias=False)
            value = RowsDocument(metadata=self.decode_metadata(metadata), rows=value.rows)
        return self._document.encode(value)
