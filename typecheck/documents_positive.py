""" 本文とメタの型を、Repository・固定ファイルサービスの両方で推論できる。
"""
from pathlib import Path
from typing import Any, assert_type
from collections.abc import Generator

from pydantic import BaseModel

from DataManager import (
    FileService, Hdf5RowsSerializer, ObjectRepository, RowsDocument, RowsRepository, TwoTableCsvSerializer, VersionedRowsRepository, YamlRowsSerializer,
)


class Metadata(BaseModel):
    version: int


class Measurement(BaseModel):
    value: float


def accepted(directory: Path):
    """ 呼出側でcastをせず、復元先を指定した型を使えることを確認する。
    """
    repository = RowsRepository(model=Measurement, metadata_model=Metadata, base_directory=directory)
    document: RowsDocument[Metadata, Measurement] = repository.load_document("data.jsonl")
    value: int = document.metadata.version
    rows: list[Measurement] = document.rows
    repository.save_document("copy.jsonl", RowsDocument(metadata=Metadata(version=value), rows=rows))
    restored: RowsDocument[Metadata, Measurement] = repository.load_document('data.jsonl')
    repository.save_document('data.jsonl', restored, overwrite=True)
    repository.save_document('document-copy.jsonl', restored)

def accepted_two_tables(
    directory: Path,
    serializer: TwoTableCsvSerializer,
):
    """ 二段の行型も、文書モデルの注釈からcastなしで推論できる。
    """
    class Upper(BaseModel):
        value: float

    class Lower(BaseModel):
        position: int

    class Document(BaseModel):
        metadata: dict[str, int]
        upper: list[Upper]
        lower: list[Lower]

    repository = ObjectRepository(
        model=Document,
        base_directory=directory,
        serializers_by_extension={".csv": serializer},
    )
    service = FileService(repository=repository, path="tables.csv")
    document = service.load()
    assert_type(document, Document)
    assert_type(document.upper, list[Upper])
    assert_type(document.lower, list[Lower])
    service.save_as("tables-copy.csv", document)



def accepted_yaml_rows(directory: Path):
    """ YAMLでも一覧・型付きメタの推論が同じになることを確認する。
    """
    repository = RowsRepository(
        model=Measurement,
        base_directory=directory,
        serializers_by_extension={".yaml": YamlRowsSerializer()},
    )
    assert_type(repository.load("rows.yaml"), list[Measurement])
    assert_type(
        repository.load_document("document.yaml", metadata_model=Metadata),
        RowsDocument[Metadata, Measurement],
    )
    service = FileService(repository=repository, path="rows.yaml")
    assert_type(service.load(), list[Measurement])
    service.save([Measurement(value=1)])


def configured_metadata_types(directory: Path):
    """ メタ型の既定・固定・呼出時の上書きと、旧来の型引数一つを確認する。
    """
    repository = RowsRepository(model=Measurement, metadata_model=Metadata, base_directory=directory)
    assert_type(repository.load("data.jsonl"), list[Measurement])
    assert_type(repository.load_document("data.jsonl"), RowsDocument[Metadata, Measurement])
    assert_type(
        repository.load_document("data.jsonl", metadata_model=Metadata),
        RowsDocument[Metadata, Measurement],
    )

    default = RowsRepository[Measurement](model=Measurement, base_directory=directory)
    assert_type(default.load_document("data.jsonl"), RowsDocument[dict[str, Any], Measurement])
    assert_type(default.load_document("data.jsonl", metadata_model=Metadata), RowsDocument[Metadata, Measurement])
    explicit = RowsRepository[Measurement, Metadata](model=Measurement, metadata_model=Metadata, base_directory=directory)
    assert_type(explicit.load_document("data.jsonl"), RowsDocument[Metadata, Measurement])

    raw = RowsRepository[dict[str, Any], Metadata](model=dict, metadata_model=Metadata, base_directory=directory)
    assert_type(
        raw.with_jsonl_models(("Measurement",)).load_document("data.jsonl"),
        RowsDocument[Metadata, dict[str, Any]],
    )



def accepted_hdf5_rows(directory: Path):
    """ バイナリ形式でも、本文とメタの型を通常のRowsと同じように推論できる。
    """
    repository = RowsRepository(
        model=Measurement,
        metadata_model=Metadata,
        base_directory=directory,
        serializers_by_extension={".h5": Hdf5RowsSerializer()},
    )
    assert_type(repository.load("data.h5"), list[Measurement])
    document = repository.load_document("data.h5")
    assert_type(document, RowsDocument[Metadata, Measurement])
    repository.save_document("copy.h5", document)
    assert_type(repository.load("data.h5", row_slice=slice(0, 2)), list[Measurement])
    assert_type(repository.load_document("data.h5", row_slice=slice(0, 2)), RowsDocument[Metadata, Measurement])
    repository.append("data.h5", [Measurement(value=2)])
    assert_type(repository.iter_documents("data.h5"), Generator[RowsDocument[Metadata, Measurement], None, None])
    repository.update_document("data.h5", lambda existing: existing)

    raw = RowsRepository[dict[str, Any]](model=dict, base_directory=directory)
    assert_type(raw.load("data.hdf5"), list[dict[str, Any]])
    assert_type(raw.load_document("data.hdf5"), RowsDocument[dict[str, Any], dict[str, Any]])



def accepted_versioned_selection(repository: VersionedRowsRepository[Metadata, Measurement]):
    """ 版変換があっても、選択・分割・更新の型を同じように推論できる。
    """
    assert_type(repository.load("data.h5", row_slice=slice(0, 2)), list[Measurement])
    assert_type(repository.load_document("data.h5", row_slice=slice(0, 2)), RowsDocument[Metadata, Measurement])
    assert_type(repository.iter_documents("data.h5"), Generator[RowsDocument[Metadata, Measurement], None, None])
    repository.append("data.h5", [Measurement(value=2)])
    repository.update_document("data.h5", lambda existing: existing)
