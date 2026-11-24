""" 架空の旧形式から、現在モデル・標準KV/JSONL・必要ならDataFrameへつなぐ。
"""
import argparse
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from DataManager import (
    RowsFunctionCodec, BlockRow, BlockRowsOptions, BlockRowsSerializer, CsvOptions, CsvSerializer, KvOptions,
    KvSerializer, ObjectRepository, RowsDocument, RowsRepository, Storage, VersionConverter,
    VersionedRowsRepository, CsvHeaderOptions, CsvHeaderField,
)
from DataManager.serializers.sample_capture import CaptureCsvFileSerializer, CaptureSectionSerializer, PositionalCaptureSerializer
from examples._output import example_output

SAMPLES = Path(__file__).resolve().parents[1] / "sample_data" / "extended"


class Settings(BaseModel):
    """ コメントから抽出した値も通常の項目として受け取る。
    """

    saved_at: datetime
    version: int
    saved_path: str
    threshold: float
    gain: float
    label: str


class Measurement(BaseModel):
    """ 現在の処理で使う行。旧版のreadingという名前を持ち込まない。
    """

    time: int
    value: float


class Attribute(BaseModel):
    """ ブロック内の属性一件。
    """

    name: str
    value: float
    start: int
    length: int


class BlockModel(BaseModel):
    """ 本体と属性一覧を持つ、拡張ブロックの復元先。
    """

    name: str
    ch: int
    start: int
    length: int
    attrs: list[Attribute]
    axis_mm: float
    length_mm: float

class Record(BaseModel):
    """ 複数行で一レコードとなる入力を、平坦なモデルで扱う。
    """

    name: str
    value: float
    unit: str
    status: str


def upcast(value: dict[str, Any]) -> dict[str, Any]:
    """ キャストは項目の意味の変更を担当し、空白やマーカーの解析は行わない。
    """
    return {**value, "rows": [{"time": row["time"], "value": row["reading"]} for row in value["rows"]]}


def downcast(value: dict[str, Any]) -> dict[str, Any]:
    return {**value, "rows": [{"time": row["time"], "reading": row["value"]} for row in value["rows"]]}


def upcast_capture(value: dict[str, Any]) -> dict[str, Any]:
    """ 架空の旧単位を換算する。モデル検証はキャスト連鎖の後に行う。
    """
    rows = [{"time": row["tick"], "value": float(row["reading"]) / 1000} for row in value["rows"]]
    return {**value, "rows": rows}


def decode(value: dict[str, Any]) -> RowsDocument[dict[str, Any], Measurement]:
    """ upcastの後で初めて現在モデルによる検証を行う。
    """
    return RowsDocument(metadata=value["metadata"], rows=[Measurement.model_validate(row) for row in value["rows"]])


def encode(document: RowsDocument[dict[str, Any], Measurement]) -> dict[str, Any]:
    return {"version": 1, "metadata": document.metadata, "rows": [row.model_dump() for row in document.rows]}


def run(output: Path, *, include_pandas: bool = False):
    """ 入力と出力の形式は別に選び、呼出側へ解析・版変換を散らさない。
    """
    output.mkdir(parents=True, exist_ok=False)
    if Storage.find(output) is None:
        Storage.initialize(output)

    # 値だけのコメントヘッダーへキーを割り当てる。読み取った値は通常のモデル項目として扱う。
    legacy_kv = ObjectRepository(
        model=Settings,
        base_directory=SAMPLES,
        serializers_by_extension={".txt": KvSerializer(options=KvOptions().with_value_header(("saved_at", "version", "saved_path"), skip=1))},
    )
    settings = legacy_kv.load("header_kv.txt")
    normalized = ObjectRepository(model=Settings, base_directory=output)
    normalized.save("settings.txt", settings)
    assert normalized.load("settings.txt") == settings
    assert not (output / "settings.txt").read_text(encoding="utf-8").startswith("#")

    # キーのないメタ行と旧列名を入力の文法として指定し、意味の変更は後のcastへ分ける。
    csv = CsvSerializer(
        options=CsvOptions(columns=("time", "reading")),
        metadata=CsvHeaderOptions(
            fields=(
                CsvHeaderField.value_only('version'),
                CsvHeaderField.value_only('device'),
            ),
        ),
    )
    raw_repository = RowsRepository[dict[str, Any]](
        model=dict,
        base_directory=SAMPLES,
        serializers_by_extension={".csv": csv},
    )

    # 旧辞書をupcastしてから現在モデルへ検証する。読込時の版はファイルのメタから判別する。
    versioned_repository = VersionedRowsRepository(
        repository=raw_repository,
        converter=VersionConverter(current_version=1, upcasts={0: upcast}, downcasts={1: downcast}),
        codec=RowsFunctionCodec(decode_current=decode, encode_current=encode),
        read_version=lambda metadata: int(metadata.get("version", 0)),
    )
    current = versioned_repository.load_document('values_header.csv')
    # 入力先のRepositoryを流用せず、出力先の構成へ同じ版変換・モデル変換を接続する。
    destination_repository = VersionedRowsRepository(
        repository=RowsRepository[dict[str, Any]](model=dict, base_directory=output),
        converter=VersionConverter(current_version=1, upcasts={0: upcast}, downcasts={1: downcast}),
        codec=RowsFunctionCodec(decode_current=decode, encode_current=encode),
    )
    destination_repository.save_document('current.jsonl', current)
    legacy_file = destination_repository.for_version(0)
    legacy_file.save_document('legacy.jsonl', current)
    assert legacy_file.load_document('legacy.jsonl') == current

    # 二行を一レコードへまとめる文法を指定し、RowsRepositoryからは通常の一覧として扱う。
    options = BlockRowsOptions(rows=(BlockRow.root("name", "value"), BlockRow.root("unit", "status")))
    block_serializer = BlockRowsSerializer(options=options)
    records = RowsRepository(model=Record, base_directory=SAMPLES, serializers_by_extension={".txt": block_serializer}).load(
        "multiline_records.txt",
    )
    block_output = RowsRepository(model=Record, base_directory=output, serializers_by_extension={".txt": block_serializer})
    block_output.save("records.txt", records)
    assert block_output.load("records.txt") == records

    # 二段の入力から必要な表を別々に読む。下段の列数など形式固有の解釈は専用Serializerへ任せる。
    first = RowsRepository[dict[str, Any]](
        model=dict,
        base_directory=SAMPLES,
        serializers_by_extension={".csv": CaptureSectionSerializer("first")},
    ).load_document(
        "compound.csv",
    )
    second = RowsRepository[dict[str, Any]](
        model=dict,
        base_directory=SAMPLES,
        serializers_by_extension={".csv": CaptureSectionSerializer("second")},
    ).load_document(
        "compound.csv",
    )

    # 二表を同じファイルへ保存するときは全体をまとめ、一方の保存で他方を消さない。
    whole_file = ObjectRepository[dict[str, Any]](
        model=dict,
        base_directory=output,
        serializers_by_extension={".csv": CaptureCsvFileSerializer()},
    )
    whole_file.save(
        "compound.csv",
        {
            "first": {"metadata": first.metadata, "rows": first.rows},
            "second": {"metadata": second.metadata, "rows": second.rows},
        },
    )

    # キーのない位置依存のテキストは専用Serializerで辞書へ復元し、旧単位の変換へ渡す。
    positional = ObjectRepository[dict[str, Any]](
        model=dict,
        base_directory=SAMPLES,
        serializers_by_extension={".txt": PositionalCaptureSerializer()},
    ).load(
        "positional.txt",
    )
    # 位置依存の旧入力の単位変更も、Parserではなくアプリのキャストで明示する。
    positional = VersionConverter(current_version=1, upcasts={0: upcast_capture}, downcasts={}).to_current(positional)
    positional["rows"] = [Measurement.model_validate(row).model_dump() for row in positional["rows"]]
    ObjectRepository[dict[str, Any]](model=dict, base_directory=output).save("positional.json", positional)

    if include_pandas:
        from DataManager.frames import from_frame, to_frame

        # 表計算が必要な場面だけDataFrameへ変換する。列順とdtypeを指定し、モデルへの戻し方も確認する。
        frame = to_frame(current.rows, columns=("time", "value"), dtypes={"time": "Int64", "value": "Float64"})
        assert from_frame(frame, model=Measurement) == current.rows
        channels = to_frame(second.rows, columns=tuple(second.rows[0]), dtypes={key: "Float64" for key in second.rows[0]})
        print(f"DataFrame: {frame.shape}, channels: {channels.shape}")
    print(f"KV / CSV / 複数行 / 2表 / 位置依存入力 / 版変換: {output.resolve()}")


def main():
    parser = argparse.ArgumentParser(description="合意した拡張形式の架空サンプル")
    parser.add_argument("output", type=Path, nargs="?", help="結果を残す出力先")
    parser.add_argument("--pandas", action="store_true")
    arguments = parser.parse_args()
    with example_output(arguments.output) as directory:
        run(directory, include_pandas=arguments.pandas)


if __name__ == "__main__":
    main()
