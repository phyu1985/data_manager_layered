""" ファイル入出力の入口として、形式変換と排他・保存の順序を統括する。

Repositoryがパスとロックを扱い、Serializerが形式を解釈し、
ModelBindingが辞書とモデルを相互変換する。業務フィールドの意味は扱わない。
"""
from __future__ import annotations

from collections.abc import Callable, Generator, Iterable, Mapping, Sequence
from contextlib import AbstractContextManager, closing, contextmanager, nullcontext
import os
from pathlib import Path
from typing import Any, Protocol, TypeVar, cast, overload, runtime_checkable

from pydantic import ValidationError
from typing_extensions import Generic
from typing_extensions import TypeVar as DefaultTypeVar

from DataManager.text_encoding import TextDecodingError, decode_text, encode_text, normalize_encoding
from DataManager.documents import MetadataValue, RowsDocument, normalize_row_slice
from DataManager.errors import ConfigurationError, SerializationError
from DataManager.encryption import FileProtection
from DataManager.external_editing import PlaintextEdit, view_plaintext
from DataManager.file_io import CommitGuard, lock_data_file, lock_file, read_last_nonblank_line, resolve_file_path, validate_lock_timeout, write_file_atomically
from DataManager.model_conversion import ModelBinding, ModelValue, SerializableValue
from DataManager.serializers.csv import CsvSerializer
from DataManager.serializers.kv import KvSerializer
from DataManager.serializers.json import JsonSerializer
from DataManager.serializers.jsonl import JsonlSerializer
from DataManager.serializers.yaml import YamlSerializer
from DataManager.serializers.yaml_rows import YamlRowsSerializer
from DataManager.serializers.hdf5_rows import Hdf5RowsSerializer


class ObjectSerializer(Protocol):
    """ 単一値と文字列の変換契約。専用設定はSerializer自身が保持する。
    """

    @property
    def encoding(self) -> str:
        ...

    @property
    def supports_document_merge(self) -> bool:
        ...

    def dumps(self,
        value: ModelValue,
        model_binding: ModelBinding[ModelValue],
        *,
        existing_text: str | None = None,
        template_text: str | None = None,
    ) -> str:
        ...

    def loads(self, serialized_text: str, model_binding: ModelBinding[ModelValue]) -> ModelValue:
        ...


@runtime_checkable
class ExactObjectSerializer(Protocol):
    """ 保存項目を増やさず、既存文書・テンプレートの書式を再利用する追加契約。
    """

    def dumps_exact(self,
        value: ModelValue,
        model_binding: ModelBinding[ModelValue],
        *,
        existing_text: str | None = None,
        template_text: str | None = None,
    ) -> str:
        ...


SerializedValue = DefaultTypeVar("SerializedValue", str, bytes, default=str)


class RowsSerializer(Protocol[SerializedValue]):
    """ 一覧の全件保存・読み込みを形式に依存せず呼び出すための契約。

    一覧とメタ付き文書の両方を契約に含める。メタのない形式は空dictを返す。
    空でないメタを保存できない形式は、捨てずにエラーを返す。
    メタ情報や行ごとの型判別はSerializerが扱い、Repositoryはその仕様を組み立てない。
    JSONLへの追記は、この共通契約とは別にJsonlSerializerの操作を使う。
    """

    @property
    def encoding(self) -> str | None:
        ...

    def validate_model_configuration(self, model_binding: ModelBinding[ModelValue]):
        ...

    def dumps(self, rows: Sequence[ModelValue], model_binding: ModelBinding[ModelValue]) -> SerializedValue:
        ...

    def loads(self,
        serialized_text: SerializedValue,
        model_binding: ModelBinding[ModelValue],
    ) -> list[ModelValue]:
        ...

    def dumps_document(self,
        rows: Sequence[ModelValue],
        model_binding: ModelBinding[ModelValue],
        *,
        metadata: dict[str, Any],
    ) -> SerializedValue:
        ...

    def loads_document(self,
        serialized_text: SerializedValue,
        model_binding: ModelBinding[ModelValue],
    ) -> RowsDocument[dict[str, Any], ModelValue]:
        ...


def default_object_serializers() -> dict[str, ObjectSerializer]:
    """ 標準の対応表を新しく作る。用途別の構成もここから必要な形式だけ差し替える。
    """
    return {
        ".json": JsonSerializer(),
        ".yaml": YamlSerializer(),
        ".yml": YamlSerializer(),
        ".txt": KvSerializer(),
    }


class ObjectRepository(Generic[ModelValue]):
    """ パスと拡張子でSerializerを選び、指定型の単一値を読み書きする。

    排他とアトミック保存を担当し、形式の解釈・モデル検証はSerializerへ委譲する。
    encrypted=Trueではbytes境界で暗号化し、各操作のpasswordを使う。
    encoding=Noneは読込では自動判定、保存ではUTF-8。互換入出力だけ明示指定する。
    """

    def __init__(self,
        *,
        model: type[ModelValue],
        base_directory: Path,
        serializers_by_extension: Mapping[str, ObjectSerializer] | None = None,
        template_directory: Path | None = None,
        template_name: str | Path | None = None,
        lock_timeout_seconds: float = 10,
        commit_guard: CommitGuard | None = None,
        encrypted: bool = False,
    ):
        """ 使用可能なモデル、保存先の基準、形式別Serializerを固定する。
        """
        validate_lock_timeout(lock_timeout_seconds)

        self._model_binding = ModelBinding(model)
        if self._model_binding.data_mode == "mixed":
            raise ConfigurationError("ObjectRepositoryは単一モデルまたはdictを指定してください")

        # 保存場所・排他・テンプレートを固定し、操作中に設定が変わらないようにする。
        self._base_directory = base_directory.resolve()
        self._lock_timeout_seconds = lock_timeout_seconds
        self._commit_guard = commit_guard
        self._protection = FileProtection(encrypted=encrypted)
        self._template_directory = template_directory.resolve() if template_directory is not None else None
        self._template_name = template_name
        if template_name is not None and template_directory is None:
            raise ConfigurationError("template_nameにはtemplate_directoryが必要です")

        # 呼び出し元の対応表が変更されても、登録済みの形式が変わらないようコピーする。
        self._serializers_by_extension: dict[str, ObjectSerializer] = (
            dict(serializers_by_extension)
            if serializers_by_extension is not None
            else default_object_serializers()
        )

    def _resolve_path_and_serializer(self, path: str | Path) -> tuple[Path, ObjectSerializer]:
        """ 基準ディレクトリと拡張子から、保存先と変換担当を決める。
        """
        target_path = resolve_file_path(self._base_directory, path)
        serializer = self._serializers_by_extension.get(target_path.suffix.lower())

        if serializer is None:
            raise ConfigurationError(f"未対応の拡張子です: {target_path.suffix}")

        return target_path, serializer

    def load(self, path: str | Path, *, encoding: str | None = None, password: str | None = None) -> ModelValue:
        """ ファイル内容を一度読み取り、生成時に指定した型の値へ復元する。
        """
        # 形式を選び、bytesの文字コード判定と、Serializerの文書解釈を分けて進める。
        self._protection.check_password(password)
        target_path, serializer = self._resolve_path_and_serializer(path)

        # 対象ファイルをロックし、復元に使うテキストを読み込む。
        with lock_file(target_path, timeout_seconds=self._lock_timeout_seconds, read_only=True):
            content = self._protection.decrypt(target_path.read_bytes(), password)
            serialized_text, _ = decode_text(content, encoding=encoding, legacy_encoding=serializer.encoding)

        # 読み取った内容は固定されているため、時間のかかる解析・検証はロック解放後に行う。
        return serializer.loads(serialized_text, self._model_binding)

    def _read_template_text(self,
        template_name: str | Path,
        target_path: Path,
        encoding: str | None,
        legacy_encoding: str,
    ) -> str:
        """ 固定ディレクトリ内のテンプレートを、一貫したスナップショットとして読む。
        """
        if self._template_directory is None:
            raise ConfigurationError("template_directoryを指定してください")
        if Path(template_name).is_absolute():
            raise ConfigurationError("template_nameはテンプレート内の相対パスで指定してください")

        # テンプレート名を実際のパスへ変換し、指定ディレクトリ内か確認する。
        template_path = (self._template_directory / template_name).resolve()
        if not template_path.is_relative_to(self._template_directory):
            raise ConfigurationError("テンプレートディレクトリ外は指定できません")
        if template_path == target_path:
            raise ConfigurationError("テンプレートと保存先には別のパスを指定してください")

        # テンプレートのロックを先に解放し、保存先との相互ロックを作らない。
        with lock_file(template_path, timeout_seconds=self._lock_timeout_seconds, read_only=True):
            text, _ = decode_text(template_path.read_bytes(), encoding=encoding, legacy_encoding=legacy_encoding)
            return text

    def save(self,
        path: str | Path,
        value: ModelValue,
        *,
        template_name: str | Path | None = None,
        overwrite: bool = False,
        merge_existing: bool = True,
        preserve_existing_comments: bool = False,
        existing_encoding: str | None = None,
        template_encoding: str | None = None,
        encoding: str | None = None,
        password: str | None = None,
    ):
        """ 単一値を保存する。既存ファイルの更新にはoverwrite=Trueが必要。

        merge_existing=Falseは保存項目をvalueに限定する。
        preserve_existing_comments=Trueなら、存続キーの既存コメントも引き継ぐ。
        """
        # 先に雛形を読み終え、保存先とは別のスナップショットとして扱う。
        self._protection.check_password(password)
        target_path, serializer = self._resolve_path_and_serializer(path)
        template_text = None

        # テンプレート選択がある場合、テンプレートテキストを読み込む
        selected_template = template_name if template_name is not None else self._template_name
        if selected_template is not None:
            if serializer.supports_document_merge:
                template_text = self._read_template_text(selected_template, target_path, template_encoding, serializer.encoding)
            elif template_name is not None:
                raise ConfigurationError("この形式はテンプレート合成に対応しません")
            # 構成時の既定テンプレートは、合成対応形式だけに適用する。

        # 保存項目を限定する場合は、その出力方法に対応したSerializerか確認する。
        if (
            not merge_existing
            and serializer.supports_document_merge
            and not isinstance(serializer, ExactObjectSerializer)
        ):
            raise ConfigurationError("このSerializerは保存項目を限定した文書出力に対応しません")

        # YAMLの既存読取→マージ→保存を分割せず、他の保存結果を取りこぼさないようにする。
        with lock_file(target_path, timeout_seconds=self._lock_timeout_seconds):
            # 決定版を守るため、存在確認も書き込みと同じロック内で行う。
            if target_path.exists() and not overwrite:
                raise FileExistsError(f"上書きは明示的な許可が必要です: {target_path}")

            # 上書きでもパスワードを照合し、誤入力で別の鍵へ置き換えない。
            existing_content = None
            if self._protection.encrypted and target_path.exists():
                existing_content = self._protection.decrypt(target_path.read_bytes(), password)

            # 保存先の既存内容は、上書き可否の確認から置換まで同じ排他内で扱う。
            existing_text = None
            if (
                (merge_existing or preserve_existing_comments)
                and serializer.supports_document_merge
                and target_path.exists()
            ):
                content = existing_content if existing_content is not None else target_path.read_bytes()
                existing_text, _ = decode_text(content, encoding=existing_encoding, legacy_encoding=serializer.encoding)

            # 通常保存は値を合成し、版変換後は指定された項目だけで文書を作る。
            if not merge_existing and isinstance(serializer, ExactObjectSerializer):
                serialized_text = serializer.dumps_exact(
                    value,
                    self._model_binding,
                    existing_text=existing_text,
                    template_text=template_text,
                )
            else:
                serialized_text = serializer.dumps(
                    value,
                    self._model_binding,
                    existing_text=existing_text,
                    template_text=template_text,
                )

            # 文書全体を作れた場合だけ切り替え、変換途中の内容を保存先へ見せない。
            serialized_content = self._protection.encrypt(encode_text(serialized_text, encoding=encoding, legacy_encoding=serializer.encoding), password)
            write_file_atomically(target_path, serialized_content, commit_guard=self._commit_guard)


# 既存の[Row]表記を保ち、メタ型を指定しない場合はdictを使う。
EditValue = TypeVar("EditValue")
RepositoryMetadata = DefaultTypeVar("RepositoryMetadata", bound=SerializableValue, default=dict[str, Any])


class RowsRepository(Generic[ModelValue, RepositoryMetadata]):
    """ 指定型の一覧を読み書きし、行の解釈はSerializerへ委譲する。

    modelは行型、metadata_modelはload_documentの既定メタ型を固定する。
    全件保存はアトミック置換、平文JSONLの直接追記は排他中の書込み。
    encrypted=Trueの追記はappendで全件を書き直し、passwordは操作ごとに受け取る。
    追記の途中停止では末尾が不完全になる場合がある。
    """

    def __init__(self,
        *,
        model: type[ModelValue] | tuple[type[ModelValue], ...],
        base_directory: Path,
        metadata_model: type[RepositoryMetadata] | None = None,
        serializers_by_extension: Mapping[str, RowsSerializer[Any]] | None = None,
        lock_timeout_seconds: float = 10,
        commit_guard: CommitGuard | None = None,
        encrypted: bool = False,
    ):
        """ 行とメタの復元型、保存先、形式別Serializerを固定する。
        """
        validate_lock_timeout(lock_timeout_seconds)

        self._model_binding = ModelBinding(model)
        # メタ型も生成時に固定する。省略時は従来のdictで受け取り、呼出ごとの型指定も許す。
        self._metadata_binding: ModelBinding[RepositoryMetadata] = ModelBinding(
            metadata_model if metadata_model is not None else cast(type[RepositoryMetadata], dict),
        )
        self._base_directory = base_directory.resolve()
        self._lock_timeout_seconds = lock_timeout_seconds
        self._commit_guard = commit_guard
        self._protection = FileProtection(encrypted=encrypted)

        # 呼び出し元の対応表が変更されても、登録済みの形式が変わらないようコピーする。
        self._serializers_by_extension: dict[str, RowsSerializer[Any]] = (
            dict(serializers_by_extension)
            if serializers_by_extension is not None
            else {
                ".jsonl": JsonlSerializer(),
                **({
                    ".csv": CsvSerializer(),
                    ".yaml": YamlRowsSerializer(),
                    ".yml": YamlRowsSerializer(),
                    ".h5": Hdf5RowsSerializer(),
                    ".hdf5": Hdf5RowsSerializer(),
                } if self._model_binding.data_mode != "mixed" else {}),
            }
        )

        # tagの重複や業務フィールドとの衝突は、最初の保存を待たずに検出する。
        for serializer in self._serializers_by_extension.values():
            serializer.validate_model_configuration(self._model_binding)

    def with_jsonl_models(self, model_names: Sequence[str]) -> RowsRepository[ModelValue, RepositoryMetadata]:
        """ 版変換前のdict用JSONLへ型名を接続し、元のRepositoryを変えずに返す。
        """
        if self._model_binding.data_mode != "dict":
            raise ConfigurationError("with_jsonl_modelsは版変換前のdict用Repositoryに使用してください")

        # JSONLの照合名だけを差し替え、モデル型・保存先・他形式の構成は引き継ぐ。
        serializers = {
            extension: serializer.with_document_models(model_names) if isinstance(serializer, JsonlSerializer) else serializer
            for extension, serializer in self._serializers_by_extension.items()
        }
        return RowsRepository(
            model=self._model_binding.model_classes,
            base_directory=self._base_directory,
            metadata_model=self._metadata_binding.model_classes[0],
            serializers_by_extension=serializers,
            lock_timeout_seconds=self._lock_timeout_seconds,
            commit_guard=self._commit_guard,
            encrypted=self._protection.encrypted,
        )

    def _resolve_path_and_serializer(self, path: str | Path) -> tuple[Path, RowsSerializer[Any]]:
        """ 基準ディレクトリと拡張子から、保存先と変換担当を決める。
        """
        target_path = resolve_file_path(self._base_directory, path)
        serializer = self._serializers_by_extension.get(target_path.suffix.lower())

        if serializer is None:
            raise ConfigurationError(f"未対応の拡張子です: {target_path.suffix}")

        return target_path, serializer

    def _read_document(self,
        path: Path,
        serializer: RowsSerializer[Any],
        row_slice: slice | None = None,
        *,
        encoding: str | None = None,
        password: str | None = None,
    ) -> RowsDocument[dict[str, Any], ModelValue]:
        """ 呼出側のロック下で一つの文書を読む。平文HDF5だけはdatasetから範囲を選択する。
        """
        if serializer.encoding is None and encoding is not None:
            raise ConfigurationError("バイナリ形式にはencodingを指定できません")
        if isinstance(serializer, Hdf5RowsSerializer) and not self._protection.encrypted:
            return serializer.load_file(path, self._model_binding, row_slice=row_slice)

        # 暗号化時は全体を復号してから形式を解釈する。範囲指定でもメタ全体は保つ。
        content = self._protection.decrypt(path.read_bytes(), password)
        document = self._decode_document(content, serializer, encoding=encoding)
        selection = normalize_row_slice(row_slice, len(document.rows))
        return RowsDocument(metadata=document.metadata, rows=document.rows[selection])

    def _decode_document(self,
        content: bytes,
        serializer: RowsSerializer[Any],
        *,
        encoding: str | None = None,
    ) -> RowsDocument[dict[str, Any], ModelValue]:
        """ 復号済みbytesの文字コードを確定し、Serializerで本文とメタを復元する。
        """
        if serializer.encoding is None:
            if encoding is not None:
                raise ConfigurationError("バイナリ形式にはencodingを指定できません")
            serialized: str | bytes = content
        else:
            serialized, _ = decode_text(content, encoding=encoding, legacy_encoding=serializer.encoding)
        return serializer.loads_document(serialized, self._model_binding)

    def _restore_metadata(self,
        document: RowsDocument[dict[str, Any], ModelValue],
        binding: ModelBinding[MetadataValue],
    ) -> RowsDocument[MetadataValue, ModelValue]:
        """ 本文を保ち、メタを指定モデルへ復元する。
        """
        try:
            return RowsDocument(metadata=binding.restore_value(document.metadata), rows=document.rows)
        except (ValidationError, SerializationError) as error:
            raise SerializationError(f"メタ情報のモデル検証に失敗しました: {error}") from error

    def _external_target(self, path: str | Path) -> tuple[Path, RowsSerializer[Any]]:
        """ 外部テキストエディタで扱える形式だけを受け付ける。
        """
        target, serializer = self._resolve_path_and_serializer(path)
        if serializer.encoding is None:
            raise ConfigurationError(f"外部テキストエディタで扱えない形式です: {target.suffix}")
        return target, serializer

    @overload
    def edit_external(self,
        path: str | Path,
        *,
        encoding: str | None = None,
        password: str | None = None,
        force: bool = False,
        temporary_directory: Path | None = None,
    ) -> AbstractContextManager[PlaintextEdit[RowsDocument[RepositoryMetadata, ModelValue]]]:
        ...

    @overload
    def edit_external(self,
        path: str | Path,
        *,
        decode: Callable[[RowsDocument[RepositoryMetadata, ModelValue]], EditValue],
        encoding: str | None = None,
        password: str | None = None,
        force: bool = False,
        temporary_directory: Path | None = None,
    ) -> AbstractContextManager[PlaintextEdit[EditValue]]:
        ...

    @contextmanager
    def edit_external(self,
        path: str | Path,
        *,
        decode: Callable[[RowsDocument[RepositoryMetadata, ModelValue]], EditValue] | None = None,
        encoding: str | None = None,
        password: str | None = None,
        force: bool = False,
        temporary_directory: Path | None = None,
    ) -> Generator[PlaintextEdit[RowsDocument[RepositoryMetadata, ModelValue] | EditValue], None, None]:
        """ 本文・メタを検証し、decodeの指定時は上位のモデルにも復元する。
        """
        target, serializer = self._external_target(path)

        def validate(content: bytes) -> RowsDocument[RepositoryMetadata, ModelValue] | EditValue:
            document = self._restore_metadata(self._decode_document(content, serializer, encoding=encoding), self._metadata_binding)
            return document if decode is None else decode(document)

        with PlaintextEdit.open(
            target,
            encrypted=self._protection.encrypted,
            password=password,
            validate=validate,
            commit_guard=self._commit_guard,
            temporary_directory=temporary_directory,
            lock_timeout_seconds=self._lock_timeout_seconds,
            force=force,
        ) as editing:
            yield editing

    @contextmanager
    def view_external(self,
        path: str | Path,
        *,
        password: str | None = None,
        temporary_directory: Path | None = None,
    ) -> Generator[Path, None, None]:
        """ 保存されているテキスト原文を読み取り専用の一時コピーで渡す。
        """
        target, _ = self._external_target(path)
        with view_plaintext(
            target,
            encrypted=self._protection.encrypted,
            password=password,
            temporary_directory=temporary_directory,
            lock_timeout_seconds=self._lock_timeout_seconds,
        ) as working_path:
            yield working_path

    def _write_rows(self,
        path: Path,
        serializer: RowsSerializer[Any],
        rows: Sequence[ModelValue],
        metadata: dict[str, Any] | None,
        *,
        encoding: str | None = None,
        password: str | None = None,
    ):
        """ 呼出側のロック下で一時ファイルを完成させ、編集権を確認して置き換える。
        """
        if serializer.encoding is None and encoding is not None:
            raise ConfigurationError("バイナリ形式にはencodingを指定できません")
        if isinstance(serializer, Hdf5RowsSerializer) and not self._protection.encrypted:
            # HDF5は一時ファイルへ直接書き、完成したbytesの二重保持を避ける。
            write_file_atomically(
                path,
                lambda stream: serializer.dump_to(stream, rows, self._model_binding, metadata=metadata or {}),
                commit_guard=self._commit_guard,
            )
            return

        # 行だけの保存と文書保存は区別し、JSONL等の既存の出力構造を保つ。
        content = (
            serializer.dumps(rows, self._model_binding) if metadata is None
            else serializer.dumps_document(rows, self._model_binding, metadata=metadata)
        )
        if isinstance(content, str):
            if serializer.encoding is None:
                raise ConfigurationError("文字列を返すSerializerにはencodingが必要です")
            content = encode_text(content, encoding=encoding, legacy_encoding=serializer.encoding)
        protected = self._protection.encrypt(content, password)
        write_file_atomically(path, protected, commit_guard=self._commit_guard)

    def _save_rows(self,
        path: Path,
        serializer: RowsSerializer[Any],
        rows: Sequence[ModelValue],
        metadata: dict[str, Any] | None,
        *,
        overwrite: bool,
        encoding: str | None = None,
        password: str | None = None,
    ):
        """ 全件保存では、上書き許可の確認から置換まで同じロックを保持する。
        """
        with lock_file(path, timeout_seconds=self._lock_timeout_seconds):
            if path.exists() and not overwrite:
                raise FileExistsError(f"上書きは明示的な許可が必要です: {path}")
            if self._protection.encrypted and path.exists():
                self._protection.decrypt(path.read_bytes(), password)
            self._write_rows(path, serializer, rows, metadata, encoding=encoding, password=password)

    def load(self,
        path: str | Path,
        *,
        row_slice: slice | None = None,
        encoding: str | None = None,
        password: str | None = None,
    ) -> list[ModelValue]:
        """ 一覧または指定行を返す。平文HDF5は必要な行だけをファイルから読む。
        """
        self._protection.check_password(password)
        target, serializer = self._resolve_path_and_serializer(path)
        # 範囲指定の誤りは、ファイルを開く前に通知する。
        normalize_row_slice(row_slice, 0)
        with lock_file(target, timeout_seconds=self._lock_timeout_seconds, read_only=True):
            return self._read_document(target, serializer, row_slice, encoding=encoding, password=password).rows

    def save(self,
        path: str | Path,
        rows: Sequence[ModelValue],
        *,
        overwrite: bool = False,
        encoding: str | None = None,
        password: str | None = None,
    ):
        """ 一覧全体を保存する。既存更新はoverwrite=Trueで許可する。
        """
        self._protection.check_password(password)
        target, serializer = self._resolve_path_and_serializer(path)
        self._save_rows(target, serializer, rows, None, overwrite=overwrite, encoding=encoding, password=password)

    @overload
    def load_document(self,
        path: str | Path,
        *,
        metadata_model: type[MetadataValue],
        row_slice: slice | None = None,
        encoding: str | None = None,
        password: str | None = None,
    ) -> RowsDocument[MetadataValue, ModelValue]:
        ...

    @overload
    def load_document(self,
        path: str | Path,
        *,
        row_slice: slice | None = None,
        encoding: str | None = None,
        password: str | None = None,
    ) -> RowsDocument[RepositoryMetadata, ModelValue]:
        ...

    def load_document(self,
        path: str | Path,
        *,
        metadata_model: type[MetadataValue] | None = None,
        row_slice: slice | None = None,
        encoding: str | None = None,
        password: str | None = None,
    ) -> RowsDocument[MetadataValue, ModelValue] | RowsDocument[RepositoryMetadata, ModelValue]:
        """ メタ全体と指定行を読み、構築時または呼出時のメタ型へ復元する。
        """
        self._protection.check_password(password)
        target, serializer = self._resolve_path_and_serializer(path)
        # 範囲指定の誤りは、ファイルを開く前に通知する。
        normalize_row_slice(row_slice, 0)
        with lock_file(target, timeout_seconds=self._lock_timeout_seconds, read_only=True):
            document = self._read_document(target, serializer, row_slice, encoding=encoding, password=password)

        # 本文の型はSerializer、メタの型はRepositoryの設定で確定する。
        if metadata_model is None:
            return self._restore_metadata(document, self._metadata_binding)
        return self._restore_metadata(document, ModelBinding(metadata_model))

    def save_document(self,
        path: str | Path,
        document: RowsDocument[MetadataValue, ModelValue],
        *,
        overwrite: bool = False,
        metadata_by_alias: bool = False,
        encoding: str | None = None,
        password: str | None = None,
    ):
        """ メタと本文を一体で保存する。変換失敗時には既存ファイルへ触れない。
        """
        self._protection.check_password(password)
        target, serializer = self._resolve_path_and_serializer(path)

        # メタを保存用の辞書へ揃え、本文と同じ一時ファイルに含めて確定する。
        metadata = ModelBinding(type(document.metadata)).to_dict(document.metadata, by_alias=metadata_by_alias)
        self._save_rows(target, serializer, document.rows, metadata, overwrite=overwrite, encoding=encoding, password=password)

    def iter_documents(self,
        path: str | Path,
        *,
        chunk_size: int = 1000,
        encoding: str | None = None,
        password: str | None = None,
    ) -> Generator[RowsDocument[RepositoryMetadata, ModelValue], None, None]:
        """ メタ付きの行を分割して返す。平文HDF5は反復中だけ読取ファイルとロックを保持する。

        途中で終了する場合はcontextlib.closingでイテレーターを閉じる。
        他の形式は全件を読み終えてから分割する。
        """
        if type(chunk_size) is not int or chunk_size <= 0:
            raise ValueError("chunk_sizeには正の整数を指定してください")
        self._protection.check_password(password)
        target, serializer = self._resolve_path_and_serializer(path)

        # HDF5は一つの読取ファイルを開いたまま分割する。途中終了でもclosingでファイルを閉じる。
        if serializer.encoding is None and encoding is not None:
            raise ConfigurationError("バイナリ形式にはencodingを指定できません")
        if isinstance(serializer, Hdf5RowsSerializer) and not self._protection.encrypted:
            with (
                lock_file(target, timeout_seconds=self._lock_timeout_seconds, read_only=True),
                closing(serializer.iter_file(target, self._model_binding, chunk_size=chunk_size)) as chunks,
            ):
                for document in chunks:
                    yield RowsDocument(metadata=self._metadata_binding.restore_value(document.metadata), rows=document.rows)
            return

        # 他の形式は全件の復元を終えてから分割し、反復中に別の保存内容が混ざらないようにする。
        document = self.load_document(path, encoding=encoding, password=password)
        for start in range(0, len(document.rows), chunk_size):
            yield RowsDocument(metadata=document.metadata, rows=document.rows[start:start + chunk_size])

    def update_document(self,
        path: str | Path,
        update: Callable[[RowsDocument[RepositoryMetadata, ModelValue]], RowsDocument[RepositoryMetadata, ModelValue]],
        *,
        encoding: str | None = None,
        password: str | None = None,
    ):
        """ 既存文書を読んで変更し、保存するまで一つのロックで保護する。

        updateは受け取った文書から新しい文書を返す。同じRepositoryのI/Oを中から呼ばない。
        """
        self._protection.check_password(password)
        target, serializer = self._resolve_path_and_serializer(path)
        with lock_file(target, timeout_seconds=self._lock_timeout_seconds, purpose="update"):
            # 読取と置換の間へ別端末の保存が割り込まないよう、全過程を同じ排他区間に置く。
            raw = self._read_document(target, serializer, encoding=encoding, password=password)
            current = RowsDocument(metadata=self._metadata_binding.restore_value(raw.metadata), rows=raw.rows)
            changed = update(current)
            metadata = ModelBinding(type(changed.metadata)).to_dict(changed.metadata, by_alias=False)
            self._write_rows(target, serializer, changed.rows, metadata, encoding=encoding, password=password)

    def append(self,
        path: str | Path,
        rows: Iterable[ModelValue],
        *,
        encoding: str | None = None,
        password: str | None = None,
    ):
        """ 既存のメタを保って行を追加する。失敗時に備え、全件を一時ファイルへ書き直す。

        新規作成はsave / save_documentを使う。JSONLで直接追記を優先する場合はappend_jsonlを使う。
        """
        added = list(rows)
        if not added:
            return

        # 新規作成はせず、保存済みのメタを引き継いで行だけを増やす。
        self.update_document(
            path,
            lambda document: RowsDocument(metadata=document.metadata, rows=[*document.rows, *added]),
            encoding=encoding,
            password=password,
        )

    def append_jsonl(self,
        path: str | Path,
        rows: Iterable[ModelValue],
        *,
        encoding: str | None = None,
        password: str | None = None,
    ):
        """ 既存のJSONLへ、指定型の行を末尾追加する。

        型・値のエラーでは追記しないが、直接書き込み中のI/O障害では一部が残り得る。
        """
        self._protection.check_password(password)
        target_path, serializer = self._resolve_path_and_serializer(path)

        if target_path.suffix.lower() != ".jsonl" or not isinstance(serializer, JsonlSerializer):
            raise ConfigurationError("append_jsonlはJsonlSerializerを登録した.jsonl専用です")

        # 追記対象を一度だけ取り込み、空なら保存処理を終了する。
        rows_to_append = list(rows)

        if not rows_to_append:
            return

        # 暗号文へ平文を直接追記しない。全件置換のappendなら既存メタも保てる。
        if self._protection.encrypted:
            raise ConfigurationError("暗号化JSONLにはappendを使ってください。append_jsonlは平文専用です")

        # バッチ全体を変換し、型・値のエラーで途中まで追記しないようにする。
        data_text = serializer.serialize_data_lines(rows_to_append, self._model_binding)
        metadata_text = serializer.serialize_metadata_line(self._model_binding)

        # 存在判定から書き込みまで同じロックを保持し、同時作成による上書きを防ぐ。
        with lock_file(target_path, timeout_seconds=self._lock_timeout_seconds, purpose="append"):
            # 新規ファイルはメタと本文を一体で保存し、メタだけの作成途中を見せない。
            if not target_path.exists():
                write_file_atomically(
                    target_path,
                    encode_text(metadata_text + data_text, encoding=encoding),
                    commit_guard=self._commit_guard,
                )
                return

            # 既存メタは書き換えず、新しい行だけを追加する。
            # autoは中間行の文字コードも確認するため全体を読む。既知のencoding指定なら従来の先頭・末尾確認だけで済む。
            try:
                if encoding is None:
                    _, selected_encoding = decode_text(target_path.read_bytes(), legacy_encoding=serializer.encoding)
                else:
                    selected_encoding = normalize_encoding(encoding)
            except TextDecodingError as error:
                raise SerializationError(f"JSONLの文字コードまたは末尾行を確認してください: {error}") from error
            selected_encoding = "utf-8" if selected_encoding == "utf-8-sig" else selected_encoding
            if selected_encoding not in {"utf-8", "euc_jp", "cp932", "shift_jis", "ascii"}:
                raise ConfigurationError("直接追記にはASCII互換の文字コードが必要です。save_documentで全件保存してください")
            needs_separator_newline = self._validate_existing_jsonl_file(target_path, serializer, selected_encoding)

            # 直接追記ではos.replaceがないため、書き込みと同期が終わるまで編集権のガードを保持する。
            with self._commit_guard(target_path) if self._commit_guard is not None else nullcontext():
                self._append_bytes(target_path, encode_text(data_text, encoding=selected_encoding), needs_separator_newline)

    def _append_bytes(self, target_path: Path, serialized_data_lines: bytes, needs_separator_newline: bool):
        """ 所有権を確保した区間内でのみ追記する。I/O中の強制割込はしない。
        """
        # 領域外の読取側とも同期する。保存先のガードは呼出側が先に確保している。
        with lock_data_file(target_path, timeout_seconds=self._lock_timeout_seconds, mode="ab") as stream:
            separator_newline = b"\n" if needs_separator_newline else b""
            stream.write(separator_newline + serialized_data_lines)
            stream.flush()
            os.fsync(stream.fileno())

    def _validate_existing_jsonl_file(self, target_path: Path, serializer: JsonlSerializer, encoding: str) -> bool:
        """ 既存JSONLへ追記できるか確認し、区切り改行の要否を返す。

        呼び出し元が保存先のロックを保持していることが前提。
        """
        # 先頭メタの照合を済ませてから、末尾の状態を確認する。
        with target_path.open("rb") as stream:
            # メタなし外部JSONLには追記しない。既存形式を黙って変更しない。
            metadata_line = stream.readline()

            while metadata_line and not metadata_line.strip():
                metadata_line = stream.readline()

            if not metadata_line:
                raise SerializationError("既存JSONLにメタ行がありません")

            metadata_end_offset = stream.tell()

            # 別のモデル構成で作られたファイルへ追記しないよう、先頭の設定を照合する。
            serializer.validate_metadata_line(metadata_line.decode(encoding).removeprefix("\ufeff"), self._model_binding)

            # 全行の再読み込みを避け、最後の非空行だけを検証する。
            last_data_line, last_line_offset = read_last_nonblank_line(stream)

            # 開始位置がメタ行の範囲内なら本文はまだなく、モデルとして復元する必要がない。
            if last_line_offset >= metadata_end_offset:
                try:
                    serializer.deserialize_data_line(last_data_line.decode(encoding), self._model_binding)
                except (ValueError, UnicodeError) as error:
                    raise SerializationError(f"JSONLの末尾行が不正です: {error}") from error

            stream.seek(-1, os.SEEK_END)

            return stream.read(1) != b"\n"


class RowsFileRepository(Protocol[ModelValue]):
    """ 行一覧とメタ付き文書の共通契約。版変換の有無を利用側へ漏らさない。
    """

    def load(self, path: str | Path, /) -> list[ModelValue]:
        ...

    def save(self, path: str | Path, rows: Sequence[ModelValue], /, *, overwrite: bool = False):
        ...

    def load_document(self,
        path: str | Path,
        /,
        *,
        metadata_model: type[MetadataValue],
    ) -> RowsDocument[MetadataValue, ModelValue]:
        ...

    def save_document(self,
        path: str | Path,
        document: RowsDocument[MetadataValue, ModelValue],
        /,
        *,
        overwrite: bool = False,
        metadata_by_alias: bool = False,
    ):
        ...

