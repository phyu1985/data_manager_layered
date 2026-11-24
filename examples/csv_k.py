""" k.csvを、列名なしの空白区切りと連結した版ヘッダとして読む例。
"""
import argparse
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from DataManager import CsvHeaderField, CsvHeaderOptions, CsvOptions, CsvSerializer, RowsDocument, RowsRepository


class Record(BaseModel):
    """ 列名は仮定。1列目をindex、2列目をvalue、3列目をnameとする。
    """

    index: int
    value: int
    name: str


class Metadata(BaseModel):
    """ 接頭辞#をキーへ混ぜず、Versionとして扱う。
    """

    model_config = ConfigDict(extra="forbid")
    Version: int


def sample_k(output_directory: Path | None = None) -> RowsDocument[Metadata, Record]:
    """ 見出しを自動推測せず指定し、版と本文をそれぞれモデルへ復元する。
    """
    # #Version0の#は書式、Versionはメタのキーとして宣言する。本文の列名は外から与える。
    serializer = CsvSerializer(
        options=CsvOptions(delimiter=" ", header=False, columns=("index", "value", "name")),
        metadata=CsvHeaderOptions(fields=(CsvHeaderField.compact("Version", prefix="#"),)),
    )
    repository = RowsRepository(
        model=Record,
        metadata_model=Metadata,
        base_directory=Path(__file__).resolve().parent / "csv_data",
        serializers_by_extension={".csv": serializer},
    )

    # キー名と値を確認してから再出力し、入力側と同じヘッダ書式で読み戻せることを確かめる。
    document = repository.load_document("k.csv")
    if output_directory is not None:
        output_directory.mkdir(parents=True, exist_ok=True)
        destination = RowsRepository(
            model=Record,
            metadata_model=Metadata,
            base_directory=output_directory,
            serializers_by_extension={".csv": serializer},
        )
        destination.save_document("k.csv", document)
        assert destination.load_document("k.csv") == document
    return document


def main():
    parser = argparse.ArgumentParser(description="Versionメタと列名なし空白区切りのCSV")
    parser.add_argument("output_directory", type=Path, nargs="?")
    document = sample_k(parser.parse_args().output_directory)
    print("Version:", document.metadata.Version)
    for row in document.rows:
        print(row.model_dump())


if __name__ == "__main__":
    main()
