""" dict一覧・BaseModel一覧・メタのattrs・CSVとの版互換をHDF5で確認する。
"""
import argparse
from pathlib import Path
from typing import Any

import h5py
from pydantic import BaseModel

from DataManager import (
    CsvKeyValueHeaderOptions, CsvSerializer, Hdf5RowsSerializer, RowsDocument, RowsRepository,
    VersionConverter, VersionedRowsRepository,
)
from examples._output import example_output


class Reading(BaseModel):
    index: int
    name: str
    value: float | None
    enabled: bool


class Metadata(BaseModel):
    version: int
    operator: str
    flag: int | None = None


def sample_rows(directory: Path):
    """ 同じファイルをdictとモデルで読み、Noneと0・False・空文字を区別する。
    """
    raw = RowsRepository[dict[str, Any]](model=dict, base_directory=directory)

    # None・空文字・False・数値を混ぜた人工データを作り、読み戻しで区別が保たれるか確認する。
    records = [
        {"index": 1, "name": "山田", "value": 0.0, "enabled": False},
        {"index": 2, "name": "", "value": None, "enabled": True},
    ]
    raw.save_document(
        "readings.h5",
        RowsDocument(
            metadata={"version": 1, "operator": "担当者", "flag": None},
            rows=records,
        ),
    )
    assert raw.load("readings.h5") == records

    # 同じファイルを型付きRepositoryで読み、行型とメタ型を構築時に固定する。
    typed = RowsRepository(model=Reading, metadata_model=Metadata, base_directory=directory)
    document = typed.load_document("readings.h5")
    assert document.metadata == Metadata(version=1, operator="担当者")
    assert document.rows == [Reading(**row) for row in records]

    # Repositoryの戻り値に加え、列dataset・Noneのマスク・メタattrsの実際の配置を確認する。
    with h5py.File(directory / "readings.h5", "r") as file:
        assert file["metadata"].attrs["version"] == 1
        assert isinstance(file["metadata"].attrs["flag"], h5py.Empty)
        values = file["rows/value"]
        missing = file["nulls/value"]
        columns = file["rows"]
        assert isinstance(values, h5py.Dataset) and isinstance(missing, h5py.Dataset)
        assert isinstance(columns, h5py.Group)
        assert values.compression == "gzip"
        assert missing[()].tolist() == [False, True]
        print("Metadata attrs:", dict(file["metadata"].attrs))
        print("Columns:", list(columns.keys()))
    print("Models:", document.rows)


class Attribute(BaseModel):
    name: str
    value: float


class StructuredReading(BaseModel):
    index: int
    attrs: list[Attribute] | None
    context: dict[str, str]


def sample_nested_rows(directory: Path):
    """ 子モデル・list・dictを復元し、同じファイルへ追記して指定行を読む。
    """
    repository = RowsRepository(model=StructuredReading, metadata_model=Metadata, base_directory=directory)

    # 空list・None・空dictを別の値として用意する。入れ子を単なる文字列へ読み替えない。
    first = StructuredReading(index=1, attrs=[], context={"note": "初回"})
    second = StructuredReading(index=2, attrs=None, context={})
    third = StructuredReading(index=3, attrs=[Attribute(name="length", value=2.5)], context={"note": "追記"})
    repository.save_document(
        "nested.h5",
        RowsDocument(metadata=Metadata(version=1, operator="担当者"), rows=[first, second]),
    )
    repository.append("nested.h5", [third])

    # 範囲読取でも文書全体のメタを保持する。続けてchunk単位の読取と値を照合する。
    selected = repository.load_document("nested.h5", row_slice=slice(1, 3))
    assert selected.rows == [second, third]
    assert selected.metadata.operator == "担当者"
    assert repository.load("nested.h5", row_slice=slice(-1, None)) == [third]
    chunks = list(repository.iter_documents("nested.h5", chunk_size=2))
    assert [len(chunk.rows) for chunk in chunks] == [2, 1]
    assert [row for chunk in chunks for row in chunk.rows] == [first, second, third]
    with h5py.File(directory / "nested.h5", "r") as file:
        assert file["rows/attrs"].attrs["encoding"] == "json"
    print("Nested models / selected rows:", selected.rows)


def upcast(value: dict[str, Any]) -> dict[str, Any]:
    """ 旧CSVのreadingを現在のvalueへ移す。モデル生成はcastの後で行う。
    """
    return {
        **value,
        "metadata": {"operator": value["metadata"]["operator"], "flag": None},
        "rows": [{"index": row["index"], "name": row["name"], "value": row["reading"], "enabled": row["enabled"]} for row in value["rows"]],
    }


def downcast(value: dict[str, Any]) -> dict[str, Any]:
    """ 現在の値を旧CSVの項目へ戻す。旧版にないflagは出力しない。
    """
    return {
        **value,
        "metadata": {"operator": value["metadata"]["operator"]},
        "rows": [{"index": row["index"], "name": row["name"], "reading": row["value"], "enabled": row["enabled"]} for row in value["rows"]],
    }


def sample_versioned_rows(directory: Path):
    """ CSV V0→HDF5 V1→CSV V0を同じRepositoryで読み書きする。
    """
    raw = RowsRepository[dict[str, Any]](
        model=dict,
        base_directory=directory,
        serializers_by_extension={
            ".csv": CsvSerializer(metadata=CsvKeyValueHeaderOptions.fixed_rows(2)),
            ".h5": Hdf5RowsSerializer(),
        },
    )
    raw.save_document(
        "source_v0.csv",
        RowsDocument(
            metadata={"config": 0, "operator": "担当者"},
            rows=[{"index": 1, "name": "山田", "reading": 2.5, "enabled": True}],
        ),
    )
    original = (directory / "source_v0.csv").read_bytes()

    # 旧CSVの辞書をcastして現在モデルへ戻し、保存形式だけをHDF5へ切り替える。
    repository = VersionedRowsRepository.for_models(
        repository=raw,
        converter=VersionConverter(current_version=1, upcasts={0: upcast}, downcasts={1: downcast}),
        metadata_model=Metadata,
        model_tags={Reading: "reading"},
        version_fields={0: "config"},
    )
    document = repository.load_document("source_v0.csv")

    # 現在モデルを編集して保存し、追記後もメタが残ることと、旧版への別名出力を確認する。
    document.rows[0].value = 3.5
    repository.save_document("current_v1.h5", document)
    assert repository.load_document("current_v1.h5") == document
    added = Reading(index=2, name="追加", value=None, enabled=False)
    repository.append("current_v1.h5", [added])
    document = RowsDocument(metadata=document.metadata, rows=[*document.rows, added])
    assert repository.load_document("current_v1.h5", row_slice=slice(1, 2)).rows == [added]
    repository.for_version(0).save_document("export_v0.csv", document)
    assert repository.load_document("export_v0.csv") == document
    assert (directory / "source_v0.csv").read_bytes() == original
    print("CSV V0 / HDF5 V1:", document)


def run(directory: Path):
    directory.mkdir(parents=True, exist_ok=False)
    sample_rows(directory)
    sample_nested_rows(directory)
    sample_versioned_rows(directory)
    print("Output:", directory.resolve())


def main():
    parser = argparse.ArgumentParser(description="HDF5の行一覧・attrs・版互換")
    parser.add_argument("output_directory", type=Path, nargs="?", help="結果を残す出力先")
    with example_output(parser.parse_args().output_directory) as directory:
        run(directory)


if __name__ == "__main__":
    main()
