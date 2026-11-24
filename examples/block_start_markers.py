""" レコード開始側の#と、レコード0件のヘッダだけの形式を確認する。
"""
import argparse
from pathlib import Path
from pydantic import BaseModel
from DataManager import BlockRow, BlockRowsOptions, BlockRowsSerializer, RowsRepository, SerializationError
from examples._output import example_output


class Record(BaseModel):
    name: str
    value: float


def sample_start_markers(directory: Path):
    """ 開始記号付きの複数件と、記号なしの0件を同じ設定で読み書きする。
    """
    # #はレコード先頭の独立行として扱う。最後のレコードに閉じるマーカーを要求しない。
    serializer = BlockRowsSerializer(
        options=BlockRowsOptions(
            rows=(BlockRow.root("name", "value"),),
            record_boundary="start",
        ),
    )
    repository = RowsRepository(model=Record, base_directory=directory, serializers_by_extension={".txt": serializer})
    rows = [Record(name="A", value=1), Record(name="B", value=2)]
    repository.save("records.txt", rows)
    assert repository.load("records.txt") == rows
    assert not (directory / "records.txt").read_text().rstrip().endswith("#")
    repository.save("empty.txt", [])
    assert repository.load("empty.txt") == []
    assert (directory / "empty.txt").read_text().strip() == "# name;value"
    (directory / "broken.txt").write_text("#name;value\n#\nA\n", encoding="utf-8")

    # 開始マーカーがあっても列数の不正は拒否する。欠けた値を推測で補わないことを確認する。
    try:
        repository.load("broken.txt")
    except SerializationError:
        pass
    else:
        raise AssertionError("開始側の形式でも列不足を受け付けてはいけません")


def run(directory: Path):
    directory.mkdir(parents=True, exist_ok=False)
    sample_start_markers(directory)
    print("BlockRows start markers:", directory.resolve())


def main():
    parser = argparse.ArgumentParser(description="開始側マーカーのBlockRows")
    parser.add_argument("output", type=Path, nargs="?", help="結果を残す出力先")
    with example_output(parser.parse_args().output) as directory:
        run(directory)


if __name__ == "__main__":
    main()
