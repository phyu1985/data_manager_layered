""" n.csvを読み、見出し下の区切り線と本文末尾の終了行を除く。
"""
from pathlib import Path

from pydantic import BaseModel

from DataManager import CsvHeaderField, CsvHeaderOptions, CsvOptions, CsvReadLayout, CsvSerializer, RowsRepository


class Record(BaseModel):
    """ n.csvの本文。末尾のCommentは省略できる。
    """

    No: int
    Name: str
    Value: float
    Comment: str | None


def main():
    # 先頭のメタ3項目と空白区切りの本文をそれぞれ宣言する。
    serializer = CsvSerializer(
        read_options=CsvOptions(
            delimiter=" ",
            allow_missing_last_column=True,
            read=CsvReadLayout(
                header_separator_char="-",
                body_end_marker="**以上**",
            ),
        ),
        metadata=CsvHeaderOptions(
            fields=(
                CsvHeaderField.separated("Id"),
                CsvHeaderField.separated("SystemName"),
                CsvHeaderField.separated("version"),
            ),
        ),
    )
    repository = RowsRepository(
        model=Record,
        base_directory=Path(__file__).resolve().parent / "csv_data",
        serializers_by_extension={".csv": serializer},
    )

    # 空のCommentを含む3件を復元し、終了マーカー付きの行を数えない。
    document = repository.load_document("n.csv")
    assert document.metadata == {"Id": "3", "SystemName": "hoge", "version": "3"}
    assert document.rows == [
        Record(No=1, Name="Yamada", Value=3.0, Comment=None),
        Record(No=2, Name="Suzuki", Value=32.1, Comment="Out"),
        Record(No=3, Name="Sato", Value=-12.1, Comment="In"),
    ]
    print(document.metadata)
    for row in document.rows:
        print(row.model_dump())


if __name__ == "__main__":
    main()
