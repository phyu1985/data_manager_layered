""" l.csvを読み、カンマの直後にスペースがある値も型付きの行へ復元する。
"""
from pathlib import Path

from pydantic import BaseModel

from DataManager import CsvOptions, CsvSerializer, RowsRepository


class Record(BaseModel):
    """ l.csvの整数列と真偽値列を定義する。
    """

    col1: int
    col2: bool
    col3: bool
    col4: int


def main():
    # カンマ直後の引用符外の空白を読み飛ばし、数値・真偽値をRecordの型へ復元する。
    serializer = CsvSerializer(read_options=CsvOptions(skipinitialspace=True))
    repository = RowsRepository(
        model=Record,
        base_directory=Path(__file__).resolve().parent / "csv_data",
        serializers_by_extension={".csv": serializer},
    )
    rows = repository.load("l.csv")
    assert rows == [
        Record(col1=1, col2=False, col3=True, col4=5),
        Record(col1=2, col2=True, col3=False, col4=6),
    ]
    for row in rows:
        print(row.model_dump())


if __name__ == "__main__":
    main()
