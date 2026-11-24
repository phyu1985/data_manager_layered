""" ObjectとRowsを同じcodec・版指定の構成で組み立てる例。
"""
import argparse
import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from DataManager import (
    ConfigurationError, SerializationError, FunctionCodec, ObjectModelCodec, ObjectRepository, RowsDocument, RowsFunctionCodec,
    RowsModelCodec, RowsRepository, VersionConverter, VersionedObjectRepository, VersionedRowsRepository,
)
from examples._output import example_output


class Reading(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: int


class Note(BaseModel):
    text: str


class Metadata(BaseModel):
    version: int
    source: str = "demo"


class FormatMetadata(BaseModel):
    format: int


def sample_object(directory: Path):
    """ Object直下のconfigを版として読み、現在版とV0へ保存する。
    """
    raw = ObjectRepository(model=dict, base_directory=directory)
    raw.save("source.json", {"config": 0, "old_value": 8})
    original = (directory / "source.json").read_bytes()
    converter = VersionConverter(
        current_version=1,
        upcasts={0: lambda value: {"value": value["old_value"]}},
        downcasts={1: lambda value: {"old_value": value["value"]}},
    )

    # codecは現在モデルとdictの対応だけを持つ。旧キーの変換はconverterで先に済ませる。
    codec = ObjectModelCodec(model=Reading, version_field="version", current_version=1)
    repository = VersionedObjectRepository(
        repository=raw,
        converter=converter,
        codec=codec,
        version_fields={0: "config"},
    )
    value = repository.load("source.json")
    assert value == Reading(value=8)
    repository.save("current.json", value)
    repository.for_version(0).save("export.json", value)
    assert raw.load("export.json") == {"old_value": 8, "config": 0}
    assert repository.load("export.json") == value
    assert (directory / "source.json").read_bytes() == original

    # for_modelでも同じcodecを自動構成できる。独自の組立てが不要ならこちらを入口にする。
    configured = VersionedObjectRepository.for_model(
        repository=raw,
        converter=converter,
        model=Reading,
        version_fields={0: "config"},
    )
    assert configured.load("source.json") == value


def upcast_rows(value: dict[str, Any]) -> dict[str, Any]:
    """ メタと混在行を同時に現在のキーへ移す。
    """
    rows: list[dict[str, Any]] = []
    for row in value["rows"]:
        if row["kind"] == "reading":
            rows.append({"type": "reading", "value": row["old_value"]})
        elif row["kind"] == "note":
            rows.append({"type": "note", "text": row["comment"]})
        else:
            raise ValueError("未知のkindです")
    return {**value, "metadata": {"source": value["metadata"]["device"]}, "rows": rows}


def downcast_rows(value: dict[str, Any]) -> dict[str, Any]:
    """ 現在のメタと行を、V0の固定名へ戻す。
    """
    rows: list[dict[str, Any]] = []
    for row in value["rows"]:
        if row["type"] == "reading":
            rows.append({"kind": "reading", "old_value": row["value"]})
        elif row["type"] == "note":
            rows.append({"kind": "note", "comment": row["text"]})
        else:
            raise ValueError("未知のtypeです")
    return {**value, "metadata": {"device": value["metadata"]["source"]}, "rows": rows}


def sample_rows(directory: Path):
    """ Rowsのメタ内のconfigを読み、codecの固定名をJSONLへ自動登録する。
    """
    raw = RowsRepository(model=dict, base_directory=directory)
    raw.save_document(
        "source.jsonl",
        RowsDocument(
            metadata={"config": 0, "device": "A001"},
            rows=[{"kind": "reading", "old_value": 8}, {"kind": "note", "comment": "checked"}],
        ),
    )
    original = (directory / "source.jsonl").read_bytes()
    converter = VersionConverter(current_version=1, upcasts={0: upcast_rows}, downcasts={1: downcast_rows})

    # 行の登録表を一つ作り、復元する型とJSONLへ書く固定名を揃える。
    tags: dict[type[Reading | Note], str] = {Reading: "reading", Note: "note"}
    codec = RowsModelCodec(
        metadata_model=Metadata,
        model_tags=tags,
        tag_field="type",
        version_field="version",
        current_version=1,
    )
    repository = VersionedRowsRepository(
        repository=raw,
        converter=converter,
        codec=codec,
        version_fields={0: "config"},
    )

    # 行の判別子とメタをupcastした後でモデルへ戻す。codecへ旧版の値を直接渡さない。
    document = repository.load_document("source.jsonl")
    assert document == RowsDocument(Metadata(version=1, source="A001"), [Reading(value=8), Note(text="checked")])
    repository.save_document("current.jsonl", document)
    repository.for_version(0).save_document("export.jsonl", document)
    assert repository.load_document("export.jsonl") == document
    assert repository.load("current.jsonl") == document.rows
    header = json.loads((directory / "current.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert header["__meta__"]["models"] == ["note", "reading"]
    assert header["metadata"] == {"version": 1, "source": "A001"}
    repository.save("default_metadata.jsonl", tuple(document.rows))
    assert repository.load_document("default_metadata.jsonl").metadata == Metadata(version=1)
    assert (directory / "source.jsonl").read_bytes() == original

    configured = VersionedRowsRepository.for_models(
        repository=raw,
        converter=converter,
        metadata_model=Metadata,
        model_tags=tags,
        version_fields={0: "config"},
    )
    assert configured.load_document("source.jsonl") == document


def read_format(value: dict[str, Any]) -> int:
    """ 正式な版キーがない例として、format項目から版を確定する。
    """
    return int(value["format"])


def decode_document(value: dict[str, Any]) -> RowsDocument[FormatMetadata, Reading]:
    """ 独自の現在文書を復元する。メタ検証用に空の行で呼ぶ必要はない。
    """
    return RowsDocument(
        metadata=FormatMetadata.model_validate(value["metadata"]),
        rows=[Reading.model_validate(row) for row in value["rows"]],
    )


def encode_document(value: RowsDocument[FormatMetadata, Reading]) -> dict[str, Any]:
    """ 独自の現在文書を保存辞書へ戻す。
    """
    return {"version": 2, "metadata": value.metadata.model_dump(), "rows": [row.model_dump() for row in value.rows]}


def sample_custom_readers(directory: Path):
    """ 同じ読取関数をObject直下とRowsのメタへ適用し、版キーなしのV2を扱う。
    """
    # 扱うのはV2だけなのでV0・V1の架空castは作らない。版の位置だけを読取関数へ任せる。
    converter = VersionConverter(current_version=2, upcasts={}, downcasts={})
    raw_object = ObjectRepository(model=dict, base_directory=directory)
    objects = VersionedObjectRepository(
        repository=raw_object,
        converter=converter,
        codec=FunctionCodec(
            decode_current=lambda value: Reading(value=value["value"]),
            encode_current=lambda value: {"version": 2, "format": 2, "value": value.value},
        ),
        read_version=read_format,
        version_fields={2: None},
    )
    objects.save("custom.json", Reading(value=11))
    assert raw_object.load("custom.json") == {"format": 2, "value": 11}
    assert objects.for_version(None).load("custom.json") == Reading(value=11)

    # 独自文書の組立てはRowsFunctionCodecへ接続し、Repositoryへモデル変換の分岐を増やさない。
    rows = VersionedRowsRepository(
        repository=RowsRepository(model=dict, base_directory=directory),
        converter=converter,
        codec=RowsFunctionCodec(
            decode_current=decode_document,
            encode_current=encode_document,
            metadata_model=FormatMetadata,
            model_names=("reading",),
        ),
        read_version=read_format,
        version_fields={2: None},
    )
    document = RowsDocument(metadata=FormatMetadata(format=2), rows=[Reading(value=11)])
    rows.save_document("custom.jsonl", document)
    assert rows.for_version(None).load_document("custom.jsonl") == document
    header = json.loads((directory / "custom.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert header["metadata"] == {"format": 2}
    assert header["__meta__"]["models"] == ["reading"]


def sample_invalid_configuration(directory: Path):
    """ 新旧指定の競合と版キー欠損の設定ミスを、ファイル作成前に拒否する。
    """
    converter = VersionConverter(current_version=1, upcasts={}, downcasts={})
    raw = ObjectRepository(model=dict, base_directory=directory)
    codec = ObjectModelCodec(model=Reading, version_field="version", current_version=1)

    # 矛盾した構成を意図的に渡し、保存を始める前に拒否することを確認する。
    for create in (
        lambda: VersionedObjectRepository(
            repository=raw,
            converter=converter,
            codec=codec,
            decode_current=lambda value: Reading(value=value["value"]),
        ),
        lambda: VersionedObjectRepository(repository=raw, converter=converter, codec=codec, version_fields={1: None}),
        lambda: VersionedRowsRepository.for_models(
            repository=RowsRepository(model=dict, base_directory=directory),
            converter=converter,
            metadata_model=Metadata,
            model_tags={Reading: "reading"},
            version_fields={0: "config"},
            metadata_version_fields={0: "config"},
        ),
    ):
        try:
            create()
        except ConfigurationError:
            pass
        else:
            raise AssertionError("矛盾する構成を受け付けてはいけません")

    wrong = VersionedObjectRepository(
        repository=raw,
        converter=converter,
        codec=FunctionCodec(
            decode_current=lambda value: Reading(value=value["value"]),
            encode_current=lambda value: {"version": 0, "value": value.value},
        ),
    )
    try:
        wrong.save("wrong.json", Reading(value=1))
    except SerializationError:
        pass
    else:
        raise AssertionError("現在版と異なるcodecの出力を保存してはいけません")
    assert not directory.exists()


def run(directory: Path):
    directory.mkdir(parents=True, exist_ok=False)
    sample_object(directory / "object")
    sample_rows(directory / "rows")
    sample_custom_readers(directory / "custom")
    sample_invalid_configuration(directory / "invalid")
    print("Versioned codecs:", directory.resolve())


def main():
    parser = argparse.ArgumentParser(description="Object / Rows共通のcodec構成")
    parser.add_argument("output", type=Path, nargs="?", help="結果を残す出力先")
    with example_output(parser.parse_args().output) as directory:
        run(directory)


if __name__ == "__main__":
    main()
