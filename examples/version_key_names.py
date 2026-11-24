""" V0のconfig 0とV1のversionを、現在のConfig.versionへ揃える例。
"""
import argparse
import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from DataManager import (
    BlockRow, BlockRowsOptions, BlockRowsSerializer, CsvHeaderField, CsvHeaderOptions, JsonlSerializer,
    RowsRepository, VersionConverter, VersionedRowsRepository,
)
from examples._output import example_output


class Config(BaseModel):
    """ 現在版のメタ。古いconfigというフィールドは持たせない。
    """

    version: int
    threshold: float


class Reading(BaseModel):
    """ 本文の測定行。この例では版をまたいでも構造を変えない。
    """

    time: int
    value: float


def upcast_config(document: dict[str, Any]) -> dict[str, Any]:
    """ 内部の版はversionで参照し、業務項目limitだけをthresholdへ変える。
    """
    assert document["version"] == 0
    return {**document, "metadata": {"threshold": document["metadata"]["limit"]}}


def downcast_config(document: dict[str, Any]) -> dict[str, Any]:
    """ 業務項目を旧名へ戻す。ファイルの版キーの書換えは共通処理へ任せる。
    """
    assert document["version"] == 1
    return {**document, "metadata": {"limit": document["metadata"]["threshold"]}}


def create_repository(directory: Path) -> VersionedRowsRepository[Config, Reading]:
    """ 旧ファイルの文法、内部の版、保存時の版キー、現在モデルを接続する。
    """
    # config 0という書式はヘッダへ指定する。内部のcastは引き続きversionを使う。
    legacy = BlockRowsSerializer(
        options=BlockRowsOptions(
            rows=(BlockRow.root("time", "value"),),
            metadata=CsvHeaderOptions(
                fields=(
                    CsvHeaderField.whitespace("config"),
                    CsvHeaderField.separated("limit"),
                ),
            ),
        ),
    )
    raw = RowsRepository(
        model=dict,
        base_directory=directory,
        serializers_by_extension={".blocks": legacy, ".jsonl": JsonlSerializer()},
    )
    converter = VersionConverter(
        current_version=1,
        version_field="version",
        upcasts={0: upcast_config},
        downcasts={1: downcast_config},
    )

    # version_fieldsでファイル上の版キーだけを切り替え、現在のConfigへ旧名を追加しない。
    return VersionedRowsRepository.for_models(
        repository=raw,
        converter=converter,
        metadata_model=Config,
        model_tags={Reading: "reading"},
        version_fields={0: "config", 1: "version"},
    )


def sample_version_key_names(directory: Path):
    """ V0読込→Config復元→V1保存→V0別名保存と再読を確認する。
    """
    directory.mkdir(parents=True, exist_ok=False)
    source = directory / "source_v0.blocks"
    source.write_text("config 0\nlimit: 2.5\n#time;value\n#\n0;1.2\n#\n", encoding="utf-8")
    original = source.read_bytes()
    repository = create_repository(directory)

    # V0のconfigを読んで現在モデルへ復元し、V1とV0それぞれの別名ファイルへ出力する。
    document = repository.load_document('source_v0.blocks', metadata_model=Config)
    assert document.metadata == Config(version=1, threshold=2.5)
    assert document.rows == [Reading(time=0, value=1.2)]

    repository.save_document('current_v1.jsonl', document)
    legacy = repository.for_version(0)
    legacy.save_document('export_v0.blocks', document)
    assert legacy.load_document('export_v0.blocks', metadata_model=Config) == document
    assert repository.load_document("current_v1.jsonl") == document
    assert source.read_bytes() == original

    header = json.loads((directory / "current_v1.jsonl").read_text(encoding="utf-8").splitlines()[0])

    # 出力のヘッダ表記まで確認する。版番号だけ合っていても、旧書式が変われば互換にならない。
    exported = (directory / "export_v0.blocks").read_text(encoding="utf-8").splitlines()
    assert header["metadata"] == {"version": 1, "threshold": 2.5}
    assert header["__meta__"]["models"] == ["reading"]
    assert exported[:2] == ["config 0", "limit: 2.5"]

    print("V0 input: config 0 / limit: 2.5")
    print("Current Config:", document.metadata.model_dump())
    print("V1 JSONL metadata:", header["metadata"])
    print("V0 export:", " / ".join(exported[:2]))
    print("Output:", directory.resolve())


def main():
    parser = argparse.ArgumentParser(description="V0のconfigとV1のversionの対応")
    parser.add_argument("output", type=Path, nargs="?", help="結果を残す出力先")
    with example_output(parser.parse_args().output) as directory:
        sample_version_key_names(directory)


if __name__ == "__main__":
    main()
