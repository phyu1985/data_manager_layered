""" list[dict]のCSVを、宣言した列・dtypeのDataFrameとして読む例。
"""
import argparse
from pathlib import Path
from typing import Any
from DataManager import FrameReader, RowsRepository
from examples._output import example_output


def run(directory: Path):
    directory.mkdir(parents=True, exist_ok=False)
    repository = RowsRepository[dict[str, Any]](model=dict, base_directory=directory)
    repository.save("table.csv", [{"name": "A", "value": 1.5}, {"name": "B", "value": None}])

    # 列とdtypeを読取窓口へ固定し、毎回のloadでRowsの復元後にDataFrameへ変換する。
    reader = FrameReader(repository=repository, columns=("name", "value"), dtypes={"value": "Float64"})
    frame = reader.load("table.csv")

    # 欠損を含む列がnullable型となり、行数・値・欠損位置が保たれることを確認する。
    assert frame.shape == (2, 2)
    assert str(frame["value"].dtype) == "Float64"
    assert frame.loc[0, "value"] == 1.5
    assert frame["value"].isna().sum() == 1
    print(frame)


def main():
    parser = argparse.ArgumentParser(description="DataFrameを返す読取窓口")
    parser.add_argument("output", type=Path, nargs="?", help="結果を残す出力先")
    with example_output(parser.parse_args().output) as directory:
        run(directory)


if __name__ == "__main__":
    main()
