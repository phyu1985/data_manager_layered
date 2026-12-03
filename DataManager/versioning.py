""" 辞書の隣接版変換を順に適用し、現在の処理と過去の保存仕様をつなぐ。
"""
from __future__ import annotations

from collections.abc import Callable, Generator, Iterable, Mapping, Sequence
from contextlib import AbstractContextManager
from copy import deepcopy
from pathlib import Path
from typing import Any, Generic, TypeVar, cast, overload

from pydantic import BaseModel, ValidationError

from DataManager.binary_repository import BinaryRepository
from DataManager.waveform_models import WaveformDocument, WaveformModelCodec, copy_waveform
from DataManager.errors import ConfigurationError, SerializationError
from DataManager.external_editing import PlaintextEdit
from DataManager.repositories import ObjectRepository, RowsRepository
from DataManager.documents import MetadataValue, RowsDocument, normalize_row_slice
from DataManager.model_conversion import ModelBinding, ModelValue, SerializableValue
from DataManager.rows_models import RowModel, RowsModelCodec
from DataManager.object_models import ObjectModelCodec
from DataManager.version_codecs import FunctionCodec, RowsCodec, RowsFunctionCodec, VersionCodec

DocumentValue = TypeVar("DocumentValue")
ObjectModel = TypeVar("ObjectModel", bound=BaseModel)
OtherMetadata = TypeVar("OtherMetadata", bound=SerializableValue)
DictionaryValue = dict[str, Any]
VersionCast = Callable[[DictionaryValue], DictionaryValue]


def _require_dict(value: object) -> DictionaryValue:
    """ 外部から渡されたキャスト関数の戻り値を、実行時にも確認する。
    """
    if not isinstance(value, dict):
        raise SerializationError("キャスト関数はdictを返す必要があります")
    return cast(DictionaryValue, value)


def _configured_target(version: int | None, current_version: int) -> int | None:
    """ 保存先の既定版を確定する。個々の保存要求はConverter側で改めて照合する。
    """
    if version is not None and (type(version) is not int or not 0 <= version <= current_version):
        raise ConfigurationError("保存版は0以上現在版以下の整数です")
    return version


class VersionConverter:
    """ 版番号を読み、必要な隣接版キャストだけを順番に実行する。

    upcastsのキーnはn→n+1、downcastsのキーnはn→n-1を表す。
    項目の改名・補完・廃止は注入した関数が担当し、このクラスは解釈しない。

    登録するcastは実際に通る経路だけでよい。現在版V3でV2/V3のみを扱うなら、
    upcasts={2: V2→V3の関数}、downcasts={3: V3→V2の関数}だけを指定する。
    未対応のV0/V1のために仮のcastを作る必要はない。

    版キーの欠損はV0として扱うが、値の形からV2/V3などを推測する機能はない。
    版を確定できない入力は呼出側で拒否し、辻褄合わせのcastで通さない。
    """

    def __init__(self,
        *,
        current_version: int,
        upcasts: Mapping[int, VersionCast],
        downcasts: Mapping[int, VersionCast],
        version_field: str = "version",
    ):
        if type(current_version) is not int or current_version < 0:
            raise ConfigurationError("current_versionは0以上の整数が必要です")
        if not version_field:
            raise ConfigurationError("version_fieldは空にできません")

        self._current_version = current_version
        self._version_field = version_field
        self._upcasts = dict(upcasts)
        self._downcasts = dict(downcasts)

        for source_version, conversion in self._upcasts.items():
            if type(source_version) is not int or not 0 <= source_version < current_version:
                raise ConfigurationError("upcastsのキーは0以上current_version未満が必要です")
            if not callable(conversion):
                raise ConfigurationError("upcastsにはキャスト関数が必要です")

        for source_version, conversion in self._downcasts.items():
            if type(source_version) is not int or not 1 <= source_version <= current_version:
                raise ConfigurationError("downcastsのキーは1以上current_version以下が必要です")
            if not callable(conversion):
                raise ConfigurationError("downcastsにはキャスト関数が必要です")

    @property
    def current_version(self) -> int:
        return self._current_version

    @property
    def version_field(self) -> str:
        return self._version_field

    def _validate_version(self, version: object) -> int:
        """ 欠損以外の不正値や、未対応の未来版を拒否する。
        """
        # boolはintの派生型だが、TrueをV1として読むのは入力ミスを隠す。
        if type(version) is not int or not 0 <= version <= self._current_version:
            raise SerializationError(f"未対応または不正な版番号です: {version!r}")
        return version

    def read_version(self, value: DictionaryValue) -> int:
        """ 版項目の欠損だけをV0として扱う。
        """
        return self._validate_version(value.get(self._version_field, 0))

    def to_current(self, value: DictionaryValue) -> DictionaryValue:
        """ 版項目がない辞書をV0とし、現在の保存仕様へ引き上げる。
        """
        return self.convert(value, target_version=self._current_version)

    def convert(self,
        value: DictionaryValue,
        *,
        target_version: int,
        copy_value: VersionCast = deepcopy,
    ) -> DictionaryValue:
        """ 必要な経路を確認してから、独立した作業辞書へcastを適用する。

        通常は全体をdeepcopyする。波形はcopy_valueでメタの複製と配列の保護を指定し、
        巨大な配列の全量コピーを避ける。独自の複製関数も呼出元を保護すること。
        """
        # ファイル拡張子から版を推測しない。版番号で、隣接する版の変換経路を決める。
        source_version = self.read_version(value)
        destination_version = self._validate_version(target_version)
        direction = 1 if source_version < destination_version else -1
        conversions = self._upcasts if direction == 1 else self._downcasts
        source_versions = range(source_version, destination_version, direction)

        # 後半の関数不足を先に検出し、途中までキャストしてから失敗しないようにする。
        for step_version in source_versions:
            if step_version not in conversions:
                raise ConfigurationError(f"V{step_version}→V{step_version + direction}のキャストがありません")

        # キャストが辞書を書き換えても、呼出元の値と途中失敗の影響を切り離す。
        converted_value = _require_dict(copy_value(value))
        converted_value[self._version_field] = source_version

        for step_version in source_versions:
            try:
                converted_value = _require_dict(conversions[step_version](converted_value))
            except Exception as error:
                # 元の例外を残し、どの橋渡しで失敗したかを利用側へ伝える。
                raise SerializationError(f"V{step_version}→V{step_version + direction}の変換に失敗しました") from error

            # キャスト関数は値の変換に集中し、出力版の刻印は共通処理に任せる。
            converted_value[self._version_field] = step_version + direction

        return converted_value


class _VersionFields:
    """ ファイル上の版キーを判別・記録する。Object直下とRowsのメタで同じ規則を使う。
    """

    def __init__(self,
        converter: VersionConverter,
        fields: Mapping[int, str | None] | None,
        read_version: Callable[[DictionaryValue], int] | None,
    ):
        self._converter = converter
        self._read_version = read_version
        self._fields: dict[int, str | None] = {
            version: converter.version_field for version in range(converter.current_version + 1)
        }

        # 版ごとのキー名だけを確定する。通常項目の改名・廃止はcastへ任せる。
        for version, field in (fields or {}).items():
            if type(version) is not int or not 0 <= version <= converter.current_version:
                raise ConfigurationError("版キーの対応表は0以上現在版以下の版を指定してください")
            if field is None and version != 0 and read_version is None:
                raise ConfigurationError("V1以降で版キーを省く場合はread_versionを指定してください")
            if field is not None and not field.strip():
                raise ConfigurationError("版キーは非空文字列かNoneを指定してください")
            self._fields[version] = field
        self._keys = {field for field in self._fields.values() if field is not None}
        self._keys.add(converter.version_field)

    @property
    def configuration(self) -> dict[int, str | None]:
        """ 出力版を切り替える構成へ渡すため、対応表の独立コピーを返す。
        """
        return dict(self._fields)

    def read(self, value: DictionaryValue) -> int:
        """ 明示した読取関数か版キーから版を確定し、未来版・矛盾を拒否する。
        """
        # 独自の版判定を指定した場合も、範囲や未来版の確認は共通Converterを通す。
        if self._read_version is not None:
            version = self._read_version(value)
            return self._converter.read_version({self._converter.version_field: version})

        # 版キーの欠損だけをV0とする。複数の候補がある場合は推測しない。
        present = self._keys & value.keys()
        if not present:
            return 0
        if len(present) != 1:
            raise SerializationError("複数の版キーがあります")

        # 版の値を確認した後、その版で使うキー名とも照合して取り違えを検出する。
        field = next(iter(present))
        raw = value[field]
        version = int(raw) if isinstance(raw, str) and raw.isdecimal() else raw
        version = self._converter.read_version({self._converter.version_field: version})
        if self._fields[version] != field:
            raise SerializationError(f"V{version}の版キーが対応表と一致しません")
        return version

    def _replace(self, value: DictionaryValue, version: int, field: str | None) -> DictionaryValue:
        """ 管理対象のキーだけを除き、指定先へ版を記録する。
        """
        # 既知の版キーを除いてから一つだけ記録し、業務キーや他のメタは保持する。
        result = {key: item for key, item in value.items() if key not in self._keys}
        if field is not None:
            result[field] = version
        return result

    def stamp(self, value: DictionaryValue, version: int) -> DictionaryValue:
        """ 保存版に対応するファイル上のキーへ版を記録する。
        """
        return self._replace(value, version, self._fields[version])

    def canonical(self, value: DictionaryValue, version: int) -> DictionaryValue:
        """ Objectの現在値を、converterが扱う内部の版キーへ揃える。
        """
        return self._replace(value, version, self._converter.version_field)


def _select_version_fields(
    fields: Mapping[int, str | None] | None,
    legacy_fields: Mapping[int, str | None] | None,
) -> Mapping[int, str | None] | None:
    """ Rowsの旧引数は互換入口だけで受け付け、内部では一つの指定へ揃える。
    """
    if fields is not None and legacy_fields is not None:
        raise ConfigurationError("version_fieldsとmetadata_version_fieldsは片方だけ指定してください")
    return fields if fields is not None else legacy_fields


def _output_version(target: int | None, configured: int | None, converter: VersionConverter) -> int:
    """ 呼出時の指定、構成時の指定、現在版の順で保存版を選ぶ。
    """
    selected = target if target is not None else configured
    version = converter.current_version if selected is None else selected
    return converter.read_version({converter.version_field: version})


def _decode_value(codec: VersionCodec[DocumentValue], value: DictionaryValue) -> DocumentValue:
    """ 現在版のcodecを呼び、利用側へ返すモデル検証例外を統一する。
    """
    try:
        return codec.decode(value)
    except ValidationError as error:
        raise SerializationError("現在版のモデル検証に失敗しました") from error


def _encode_value(
    codec: VersionCodec[DocumentValue],
    value: DocumentValue,
    converter: VersionConverter,
) -> DictionaryValue:
    """ codecの出力を確認し、現在版を出発点とするcastへ渡せる辞書を返す。
    """
    try:
        current = _require_dict(codec.encode(value))
    except ValidationError as error:
        raise SerializationError("保存するモデルの検証に失敗しました") from error
    if converter.read_version(current) != converter.current_version:
        raise SerializationError("codec.encodeは現在版の版番号を含めてください")
    return current


class VersionedObjectRepository(Generic[DocumentValue]):
    """ Objectの読書きへ、版の判別・cast・現在値のcodecを組み合わせる。

    repositoryはファイル操作、converterは隣接版変換、codecは現在モデルの変換を担当する。
    version_fieldsはファイル直下の版キー。テンプレートは出力版と拡張子で選ぶ。
    """

    def __init__(self,
        *,
        repository: ObjectRepository[DictionaryValue],
        converter: VersionConverter,
        codec: VersionCodec[DocumentValue] | None = None,
        target_version: int | None = None,
        read_version: Callable[[DictionaryValue], int] | None = None,
        version_fields: Mapping[int, str | None] | None = None,
        templates_by_version: Mapping[int, Mapping[str, str | Path]] | None = None,
        # 旧呼出しの互換引数。新規構成はcodecを指定する。
        decode_current: Callable[[DictionaryValue], DocumentValue] | None = None,
        encode_current: Callable[[DocumentValue], DictionaryValue] | None = None,
    ):
        # 旧関数指定をcodecへ接続し、この後の処理を一つの経路へ揃える。
        if codec is not None:
            if decode_current is not None or encode_current is not None:
                raise ConfigurationError("codecとdecode_current / encode_currentは併用できません")
        else:
            if decode_current is None or encode_current is None:
                raise ConfigurationError("codecかdecode_current / encode_currentの組を指定してください")
            codec = FunctionCodec(decode_current=decode_current, encode_current=encode_current)

        self._repository = repository
        self._converter = converter
        self._codec = codec
        self._target_version = _configured_target(target_version, converter.current_version)
        self._read_version = read_version
        self._version_fields = _VersionFields(converter, version_fields, read_version)

        # 出力版ごとの雛形を、拡張子で選べる独立した対応表へ揃える。
        self._templates_by_version: dict[int, dict[str, str | Path]] = {}
        for version, templates in (templates_by_version or {}).items():
            if type(version) is not int or not 0 <= version <= converter.current_version:
                raise ConfigurationError("テンプレートの版は0以上現在版以下の整数です")
            normalized: dict[str, str | Path] = {}
            for extension, name in templates.items():
                if not extension.startswith(".") or extension.lower() in normalized:
                    raise ConfigurationError("テンプレートの拡張子は重複のないドット付きの名前です")
                if not str(name) or Path(name).is_absolute():
                    raise ConfigurationError("テンプレート名は固定ディレクトリ内の相対パスです")
                normalized[extension.lower()] = name
            self._templates_by_version[version] = normalized

    @classmethod
    def for_model(cls,
        *,
        repository: ObjectRepository[DictionaryValue],
        converter: VersionConverter,
        model: type[ObjectModel],
        target_version: int | None = None,
        read_version: Callable[[DictionaryValue], int] | None = None,
        version_fields: Mapping[int, str | None] | None = None,
        templates_by_version: Mapping[int, Mapping[str, str | Path]] | None = None,
    ) -> VersionedObjectRepository[ObjectModel]:
        """ 現在モデル一つのcodecを構成し、標準のRepository接続へ渡す。
        """
        codec = ObjectModelCodec(
            model=model,
            version_field=converter.version_field,
            current_version=converter.current_version,
        )
        return VersionedObjectRepository(
            repository=repository,
            converter=converter,
            codec=codec,
            target_version=target_version,
            read_version=read_version,
            version_fields=version_fields,
            templates_by_version=templates_by_version,
        )

    def for_version(self, target_version: int | None) -> VersionedObjectRepository[DocumentValue]:
        """ codecや読取規則を保ち、保存版だけを変えた独立した構成を返す。
        """
        return VersionedObjectRepository(
            repository=self._repository,
            converter=self._converter,
            codec=self._codec,
            target_version=target_version,
            read_version=self._read_version,
            version_fields=self._version_fields.configuration,
            templates_by_version=self._templates_by_version,
        )

    def load(self, path: str | Path, *, encoding: str | None = None, password: str | None = None) -> DocumentValue:
        """ 生の項目を辞書で読み、現在版へcastしてからcodecで復元する。
        """
        # ファイル直下から版を判別し、cast用の内部キーにも記録する。
        source = self._repository.load(path, encoding=encoding, password=password)
        source[self._converter.version_field] = self._version_fields.read(source)

        # 旧キーを使うcastを終えてから、管理キーを現在の内部名へ揃える。
        current = self._converter.to_current(source)
        current = self._version_fields.canonical(current, self._converter.current_version)
        return _decode_value(self._codec, current)

    def save(self,
        path: str | Path,
        value: DocumentValue,
        *,
        target_version: int | None = None,
        overwrite: bool = False,
        existing_encoding: str | None = None,
        template_encoding: str | None = None,
        encoding: str | None = None,
        password: str | None = None,
    ):
        """ 現在値をcodecで辞書化し、保存版へcastして出力する。
        """
        # 保存版を選び、codecが返した現在版の辞書を確認する。
        version = _output_version(target_version, self._target_version, self._converter)
        current = _encode_value(self._codec, value, self._converter)

        # 項目を保存版へ変換し、ファイル上の版キーを最後に記録する。
        output = self._converter.convert(current, target_version=version)
        output = self._version_fields.stamp(output, version)

        # 出力版と拡張子に合う雛形を選ぶ。別版の雛形は流用しない。
        extension = Path(path).suffix.lower()
        configured_extensions = {suffix for templates in self._templates_by_version.values() for suffix in templates}
        template = self._templates_by_version.get(version, {}).get(extension)
        if extension in configured_extensions and template is None:
            raise ConfigurationError(f"V{version}の{extension}用テンプレートが未指定です")

        # 保存項目はcast結果に限定し、既存文書からは書式だけを引き継ぐ。
        self._repository.save(
            path,
            output,
            overwrite=overwrite,
            merge_existing=False,
            preserve_existing_comments=True,
            template_name=template,
            existing_encoding=existing_encoding,
            template_encoding=template_encoding,
            encoding=encoding,
            password=password,
        )


class VersionedRowsRepository(Generic[MetadataValue, ModelValue]):
    """ Rowsの読書きへ、版の判別・cast・現在文書のcodecを組み合わせる。

    passwordは元のRepositoryだけへ渡し、castとcodecに暗号処理を持ち込まない。

    Objectと同じ接続方法で、メタと本文を一つの文書として変換する。
    version_fieldsの対象はメタ内の版キー。メタの型と既定値はcodecが管理する。
    """

    def __init__(self,
        *,
        repository: RowsRepository[DictionaryValue],
        converter: VersionConverter,
        codec: RowsCodec[MetadataValue, ModelValue] | None = None,
        target_version: int | None = None,
        read_version: Callable[[DictionaryValue], int] | None = None,
        version_fields: Mapping[int, str | None] | None = None,
        # 旧呼出しの互換引数。メタ型も新規構成ではcodecへ指定する。
        decode_current: Callable[[DictionaryValue], RowsDocument[MetadataValue, ModelValue]] | None = None,
        encode_current: Callable[[RowsDocument[MetadataValue, ModelValue]], DictionaryValue] | None = None,
        metadata_version_fields: Mapping[int, str | None] | None = None,
        metadata_model: type[MetadataValue] | None = None,
    ):
        if converter.version_field in {"metadata", "rows"}:
            raise ConfigurationError("版項目はmetadata / rows以外にしてください")
        fields = _select_version_fields(version_fields, metadata_version_fields)
        self._version_fields = _VersionFields(converter, fields, read_version)

        # 旧引数は互換用codecへまとめる。新しい構成ではメタ型もcodecへ一度だけ指定する。
        if codec is not None:
            if decode_current is not None or encode_current is not None or metadata_model is not None:
                raise ConfigurationError("codecとdecode_current / encode_current / metadata_modelは併用できません")
        else:
            if decode_current is None or encode_current is None:
                raise ConfigurationError("codecかdecode_current / encode_currentの組を指定してください")
            codec = RowsFunctionCodec(
                decode_current=decode_current,
                encode_current=encode_current,
                metadata_model=metadata_model,
                metadata_defaults=self._version_fields.stamp({}, converter.current_version),
            )

        # codecに固定名があればJSONLも同じ表へ接続し、登録の二重管理を防ぐ。
        model_names = codec.model_names
        self._repository = repository
        if model_names is not None:
            self._repository = repository.with_jsonl_models(model_names)
        self._converter = converter
        self._codec = codec
        self._target_version = _configured_target(target_version, converter.current_version)
        self._read_version = read_version

    @classmethod
    def for_models(cls,
        *,
        repository: RowsRepository[DictionaryValue],
        converter: VersionConverter,
        metadata_model: type[OtherMetadata],
        model_tags: Mapping[type[RowModel], str],
        tag_field: str = "type",
        target_version: int | None = None,
        read_version: Callable[[DictionaryValue], int] | None = None,
        version_fields: Mapping[int, str | None] | None = None,
        metadata_version_fields: Mapping[int, str | None] | None = None,
    ) -> VersionedRowsRepository[OtherMetadata, RowModel]:
        """ 現在のメタ・行モデルのcodecを構成し、標準のRepository接続へ渡す。
        """
        fields = _select_version_fields(version_fields, metadata_version_fields)
        field = (fields or {}).get(converter.current_version, converter.version_field)
        defaults = {field: converter.current_version} if field is not None else {}

        # 現在の行・メタモデルと固定型名をcodecへ集約し、Repositoryへ同じ対応を重ねて定義しない。
        codec = RowsModelCodec(
            metadata_model=metadata_model,
            model_tags=model_tags,
            tag_field=tag_field,
            version_field=converter.version_field,
            current_version=converter.current_version,
            metadata_defaults=defaults,
        )
        return VersionedRowsRepository(
            repository=repository,
            converter=converter,
            codec=codec,
            target_version=target_version,
            read_version=read_version,
            version_fields=fields,
        )

    def for_version(self, target_version: int | None) -> VersionedRowsRepository[MetadataValue, ModelValue]:
        """ codecや読取規則を保ち、保存版だけを変えた独立した構成を返す。
        """
        return VersionedRowsRepository(
            repository=self._repository,
            converter=self._converter,
            codec=self._codec,
            target_version=target_version,
            read_version=self._read_version,
            version_fields=self._version_fields.configuration,
        )

    def _document(self, value: DictionaryValue) -> RowsDocument[DictionaryValue, DictionaryValue]:
        """ cast結果からメタと行を取り出し、文書の版キーを揃える。
        """
        # castの戻り値を文書の形へ揃え、保存先に記録するメタ内の版キーも合わせる。
        metadata = dict(_require_dict(value.get("metadata")))
        raw_rows = value.get("rows")
        if not isinstance(raw_rows, list):
            raise SerializationError("rowsは辞書のリストが必要です")
        rows = [_require_dict(row) for row in cast(list[object], raw_rows)]
        version = self._converter.read_version(value)
        return RowsDocument(metadata=self._version_fields.stamp(metadata, version), rows=rows)

    def _decode_document(self,
        document: RowsDocument[DictionaryValue, DictionaryValue],
    ) -> RowsDocument[MetadataValue, ModelValue]:
        """ メタと行をまとめて現在版へ変換し、codecで型を確定する。
        """
        # ファイル固有の版キーを内部の共通位置へ置き、文書全体をcastする。
        payload = {
            self._converter.version_field: self._version_fields.read(document.metadata),
            "metadata": document.metadata,
            "rows": document.rows,
        }
        current = self._converter.to_current(payload)

        # codecへ渡す前に、メタの版キーも現在版の名前へ揃える。
        normalized = self._document(current)
        return _decode_value(self._codec, {**current, "metadata": normalized.metadata, "rows": normalized.rows})

    def _encode_document(self,
        document: RowsDocument[MetadataValue, ModelValue],
        version: int,
    ) -> RowsDocument[DictionaryValue, DictionaryValue]:
        """ 現在文書を辞書へ戻し、メタと行を出力版へ一緒に変換する。
        """
        current = _encode_value(self._codec, document, self._converter)
        normalized = self._document(current)
        current = {**current, "metadata": normalized.metadata, "rows": normalized.rows}

        return self._document(self._converter.convert(current, target_version=version))

    def edit_external(self,
        path: str | Path,
        *,
        encoding: str | None = None,
        password: str | None = None,
        force: bool = False,
        temporary_directory: Path | None = None,
    ) -> AbstractContextManager[PlaintextEdit[RowsDocument[MetadataValue, ModelValue]]]:
        """ 保存形式で編集し、現行モデルまで復元できることを反映前に確認する。
        """
        return self._repository.edit_external(
            path,
            decode=self._decode_document,
            encoding=encoding,
            password=password,
            force=force,
            temporary_directory=temporary_directory,
        )

    def view_external(self,
        path: str | Path,
        *,
        password: str | None = None,
        temporary_directory: Path | None = None,
    ) -> AbstractContextManager[Path]:
        """ 保存版の原文を参照する。
        """
        return self._repository.view_external(path, password=password, temporary_directory=temporary_directory)

    def load(self,
        path: str | Path,
        *,
        row_slice: slice | None = None,
        encoding: str | None = None,
        password: str | None = None,
    ) -> list[ModelValue]:
        """ 全体の版変換後に指定行を返す。メタも必要ならload_documentを使う。
        """
        return self.load_document(path, row_slice=row_slice, encoding=encoding, password=password).rows

    @overload
    def load_document(self,
        path: str | Path,
        *,
        metadata_model: type[OtherMetadata],
        row_slice: slice | None = None,
        encoding: str | None = None,
        password: str | None = None,
    ) -> RowsDocument[OtherMetadata, ModelValue]:
        ...

    @overload
    def load_document(self,
        path: str | Path,
        *,
        row_slice: slice | None = None,
        encoding: str | None = None,
        password: str | None = None,
    ) -> RowsDocument[MetadataValue, ModelValue]:
        ...

    def load_document(self,
        path: str | Path,
        *,
        metadata_model: type[OtherMetadata] | None = None,
        row_slice: slice | None = None,
        encoding: str | None = None,
        password: str | None = None,
    ) -> RowsDocument[MetadataValue, ModelValue] | RowsDocument[OtherMetadata, ModelValue]:
        """ 文書全体のcastを終えてから行を選び、メタと一緒に返す。
        """
        # 範囲の書式だけを先に確認し、実際の選択は文書全体のcast後に行う。
        normalize_row_slice(row_slice, 0)

        # castは件数や他の行を参照できるため、部分読取を変換前へ押し込まない。
        document = self._decode_document(self._repository.load_document(path, encoding=encoding, password=password))
        selection = normalize_row_slice(row_slice, len(document.rows))
        selected = RowsDocument(metadata=document.metadata, rows=document.rows[selection])
        if metadata_model is None:
            return selected

        # 呼出時のメタ型指定は、保存用codecを変更しない。
        metadata = ModelBinding(type(document.metadata)).to_dict(document.metadata, by_alias=False)
        return RowsDocument(metadata=ModelBinding(metadata_model).restore_value(metadata), rows=selected.rows)

    def iter_documents(self,
        path: str | Path,
        *,
        chunk_size: int = 1000,
        encoding: str | None = None,
        password: str | None = None,
    ) -> Generator[RowsDocument[MetadataValue, ModelValue], None, None]:
        """ castが参照する全体を保持し、現在版へ変換してから分割する。
        """
        if type(chunk_size) is not int or chunk_size <= 0:
            raise ValueError("chunk_sizeには正の整数を指定してください")

        # castは他の行や件数も参照できるため、全体の変換が済んだ現在モデルを分割する。
        document = self.load_document(path, encoding=encoding, password=password)
        for start in range(0, len(document.rows), chunk_size):
            yield RowsDocument(metadata=document.metadata, rows=document.rows[start:start + chunk_size])

    def update_document(self,
        path: str | Path,
        update: Callable[[RowsDocument[MetadataValue, ModelValue]], RowsDocument[MetadataValue, ModelValue]],
        *,
        encoding: str | None = None,
        password: str | None = None,
    ):
        """ 現在モデルを変更し、元の保存版へ戻すまで同じロックで保護する。

        保存版が設定と異なるファイルは更新しない。update内からRepositoryのI/Oを呼ばない。
        """
        version = _output_version(None, self._target_version, self._converter)

        def convert_and_update(raw: RowsDocument[DictionaryValue, DictionaryValue]) -> RowsDocument[DictionaryValue, DictionaryValue]:
            # 古い決定版を、更新に伴って現在の保存版へ上書きしない。
            if self._version_fields.read(raw.metadata) != version:
                raise ConfigurationError("更新先と出力版が異なります。別ファイルへsave_documentしてください")
            current = self._decode_document(raw)
            return self._encode_document(update(current), version)

        # 読取からcast・変更・保存までを、元のRepositoryの一つのロックで保護する。
        self._repository.update_document(path, convert_and_update, encoding=encoding, password=password)

    def append(self,
        path: str | Path,
        rows: Iterable[ModelValue],
        *,
        encoding: str | None = None,
        password: str | None = None,
    ):
        """ 元の保存版を保って行を追加する。全件の変換と保存を一つのロックで保護する。
        """
        added = list(rows)
        if not added:
            return
        self.update_document(
            path,
            lambda document: RowsDocument(metadata=document.metadata, rows=[*document.rows, *added]),
            encoding=encoding,
            password=password,
        )

    def save(self,
        path: str | Path,
        rows: Sequence[ModelValue],
        *,
        overwrite: bool = False,
        target_version: int | None = None,
        metadata: MetadataValue | None = None,
        encoding: str | None = None,
        password: str | None = None,
    ):
        """ 行一覧を全件保存する。省略したメタはcodecの現在モデルで補う。
        """
        # メタの既定値・必須項目の検証はcodecへ任せ、Repositoryに型情報を持たせない。
        if metadata is None:
            defaults = self._version_fields.stamp({}, self._converter.current_version)
            try:
                metadata = self._codec.decode_metadata(defaults)
            except (ValidationError, SerializationError) as error:
                raise SerializationError("メタ情報が必要です。metadataを指定するかsave_documentを使ってください") from error
        self.save_document(
            path,
            RowsDocument(metadata=metadata, rows=list(rows)),
            overwrite=overwrite,
            target_version=target_version,
            encoding=encoding,
            password=password,
        )

    def save_document(self,
        path: str | Path,
        document: RowsDocument[OtherMetadata, ModelValue],
        *,
        target_version: int | None = None,
        overwrite: bool = False,
        metadata_by_alias: bool = False,
        encoding: str | None = None,
        password: str | None = None,
    ):
        """ 現在文書をcodecで辞書化し、メタと行を一緒にdowncastして保存する。
        """
        if metadata_by_alias:
            raise ConfigurationError("版付きメタの出力名変更はcastで指定してください。metadata_by_aliasはFalseです")

        # 呼出時・構築時の指定から保存版を選び、メタと本文を一緒に出力版へ変換する。
        version = _output_version(target_version, self._target_version, self._converter)
        current_document = cast(RowsDocument[MetadataValue, ModelValue], document)
        converted = self._encode_document(current_document, version)

        # 変換済みの文書だけを元のRepositoryへ渡し、排他と原子的保存を委譲する。
        self._repository.save_document(path, converted, overwrite=overwrite, encoding=encoding, password=password)


class VersionedWaveformRepository(Generic[MetadataValue]):
    """ バイナリ波形の版変換と、現在の型付きMeta・配列のcodecを接続する。

    V0 / V1の物理形式は元のBinaryRepositoryが選び、項目や値の変更はcastへ任せる。
    """

    def __init__(self,
        *,
        repository: BinaryRepository[DictionaryValue],
        converter: VersionConverter,
        codec: VersionCodec[WaveformDocument[MetadataValue]],
        target_version: int | None = None,
        read_version: Callable[[DictionaryValue], int] | None = None,
    ):
        self._repository = repository
        self._converter = converter
        self._codec = codec
        self._target_version = _configured_target(target_version, converter.current_version)
        self._read_version = read_version
        self._version_fields = _VersionFields(converter, None, read_version)

    @classmethod
    def for_model(cls,
        *,
        repository: BinaryRepository[DictionaryValue],
        converter: VersionConverter,
        model: type[OtherMetadata],
        target_version: int | None = None,
        read_version: Callable[[DictionaryValue], int] | None = None,
    ) -> VersionedWaveformRepository[OtherMetadata]:
        """ 現在Metaのcodecを自動構成し、配列と一緒に扱う入口を作る。
        """
        return VersionedWaveformRepository(
            repository=repository,
            converter=converter,
            codec=WaveformModelCodec(
                metadata_model=model,
                version_field=converter.version_field,
                current_version=converter.current_version,
            ),
            target_version=target_version,
            read_version=read_version,
        )

    def for_version(self, target_version: int | None) -> VersionedWaveformRepository[MetadataValue]:
        """ 読取規則とcodecを保ち、保存版だけを切り替えた構成を返す。
        """
        return VersionedWaveformRepository(
            repository=self._repository,
            converter=self._converter,
            codec=self._codec,
            target_version=target_version,
            read_version=self._read_version,
        )

    def load(self, path: str | Path) -> WaveformDocument[MetadataValue]:
        """ 生の波形文書をupcastし、現在Metaと配列へ復元する。
        """
        # Serializerが物理形式から版と配列を復元した後で、文書全体をcastする。
        source = self._repository.load(path)
        source[self._converter.version_field] = self._version_fields.read(source)

        # 読込直後の配列には外部の参照がない。メタだけを複製してcastへ渡す。
        current = self._converter.convert(
            source,
            target_version=self._converter.current_version,
            copy_value=lambda value: copy_waveform(value, protect_data=False),
        )
        current = self._version_fields.canonical(current, self._converter.current_version)
        return _decode_value(self._codec, current)

    def save(self,
        path: str | Path,
        value: WaveformDocument[MetadataValue],
        *,
        target_version: int | None = None,
        overwrite: bool = False,
    ):
        """ 配列をJSON化せずdowncastし、選択した物理形式へ保存する。
        """
        # 保存版を決め、型付きメタと主配列を版変換へ渡す共通辞書へ戻す。
        version = _output_version(target_version, self._target_version, self._converter)
        current = _encode_value(self._codec, value, self._converter)

        # 配列は読取専用ビューで共有する。値を変えるcastは新しい配列を作る。
        output = self._converter.convert(
            current,
            target_version=version,
            copy_value=lambda value: copy_waveform(value, protect_data=True),
        )
        output = self._version_fields.canonical(output, version)
        self._repository.save(path, output, overwrite=overwrite)


# 旧名は移行用の別名。パスを受け取る部品はRepositoryとして扱う。
VersionedObjectService = VersionedObjectRepository
VersionedRowsService = VersionedRowsRepository
