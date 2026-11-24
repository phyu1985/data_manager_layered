""" 旧CSVをupcastして現在モデルで処理し、metaごとJSONL・旧CSVへ保存する例。
"""
import argparse
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from DataManager import (
    CsvSerializer, JsonlSerializer, RowsDocument, RowsRepository, VersionConverter, VersionedRowsRepository,
    CsvKeyValueHeaderOptions,
)
from examples._output import example_output


class CaptureMetadata(BaseModel):
    """ 現在版のmeta。旧名deviceはキャストでinstrumentへ変更する。
    """

    version: int
    instrument: str


class Reading(BaseModel):
    """ 現在版の測定行。
    """

    time: int
    value: float


def upcast_capture(document: dict[str, Any]) -> dict[str, Any]:
    """ metaと本文を同じ版の構造へ変える。廃止項目は引き継がない。
    """
    return {
        **document,
        "metadata": {"instrument": document["metadata"]["device"]},
        "rows": [{"time": row["time"], "value": row["reading"]} for row in document["rows"]],
    }


def downcast_capture(document: dict[str, Any]) -> dict[str, Any]:
    """ 旧版が理解できるmeta名と本文名へ戻す。
    """
    return {
        **document,
        "metadata": {"device": document["metadata"]["instrument"]},
        "rows": [{"time": row["time"], "reading": row["value"]} for row in document["rows"]],
    }


def rows_example(directory: Path):
    """ CSVの旧meta・旧本文を読み、現在JSONLと旧版CSVへ出し分ける。
    """
    # CSVの旧ヘッダとJSONLを同じraw Repositoryへ登録し、形式の違いをcastから切り離す。
    raw_repository = RowsRepository[dict[str, Any]](
        model=dict,
        base_directory=directory,
        serializers_by_extension={
            ".csv": CsvSerializer(metadata=CsvKeyValueHeaderOptions.until_blank_line()),
            ".jsonl": JsonlSerializer(),
        },
    )
    raw_repository.save_document(
        "source.csv",
        RowsDocument(
            metadata={"version": 0, "device": "A001", "unused": "discard"},
            rows=[{"time": 0, "reading": 1.2}],
        ),
    )

    # メタ型と行モデルを一度登録する。メタと本文を一文書としてcastしてから復元する。
    repository = VersionedRowsRepository.for_models(
        repository=raw_repository,
        converter=VersionConverter(current_version=1, upcasts={0: upcast_capture}, downcasts={1: downcast_capture}),
        metadata_model=CaptureMetadata,
        model_tags={Reading: "Reading"},
    )
    document = repository.load_document('source.csv', metadata_model=CaptureMetadata)
    assert document.metadata == CaptureMetadata(version=1, instrument="A001")
    repository.save_document('current.jsonl', document)

    # 旧CSVへの保存前にdowncastし、旧メタ名・旧列名へ戻した値をSerializerへ渡す。
    legacy = repository.for_version(0)
    legacy.save_document('legacy.csv', document)
    assert legacy.load_document('legacy.csv', metadata_model=CaptureMetadata) == document
    import json

    # 利用者メタとJSONLのmodelsをそれぞれ確認する。型照合情報を業務メタへ混ぜない。
    meta = json.loads((directory / "current.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert meta["__meta__"]["models"] == ["Reading"]
    assert meta["metadata"] == {"instrument": "A001", "version": 1}
    saved = raw_repository.load_document("legacy.csv")
    assert saved.metadata == {"device": "A001", "version": "0"}
    assert saved.rows == [{"time": "0", "reading": "1.2"}]


def run(directory: Path):
    directory.mkdir(parents=True, exist_ok=False)
    rows_example(directory)
    print(f"Versioned rows: {directory.resolve()}")


def main():
    parser = argparse.ArgumentParser(description="VersionedRowsRepositoryの単独例")
    parser.add_argument("output", type=Path, nargs="?", help="結果を残す出力先")
    with example_output(parser.parse_args().output) as directory:
        run(directory)


if __name__ == "__main__":
    main()
