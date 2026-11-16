""" list[dict]のCSVを、宣言した列・dtypeのDataFrameとして読む例。
"""
import argparse
from pathlib import Path
from typing import Any
from DataManager import FrameReader, RowsRepository


def main():
    parser = argparse.ArgumentParser(description="DataFrameを返す読取窓口")
    parser.add_argument("output", type=Path)
    directory = parser.parse_args().output
    directory.mkdir(parents=True, exist_ok=False)
    repository = RowsRepository[dict[str, Any]](model=dict, base_directory=directory)
    repository.save("table.csv", [{"name": "A", "value": 1.5}, {"name": "B", "value": None}])
    reader = FrameReader(repository=repository, columns=("name", "value"), dtypes={"value": "Float64"})
    frame = reader.load("table.csv")
    assert frame.shape == (2, 2)
    assert str(frame["value"].dtype) == "Float64"
    assert frame.loc[0, "value"] == 1.5
    assert frame["value"].isna().sum() == 1
    print(frame)


if __name__ == "__main__":
    main()
