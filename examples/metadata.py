""" CSVの3種類の境界とJSONLを、同じメタ情報APIで入出力する。
"""
import argparse
from pathlib import Path

from pydantic import BaseModel

from DataManager import CsvKeyValueHeaderOptions, CsvSerializer, JsonlSerializer, RowsDocument, RowsRepository
from examples._output import example_output


class FileMetadata(BaseModel):
    """ ファイル全体に属する値。保存形式の制御情報を混ぜない。
    """

    version: int
    device: str


class Measurement(BaseModel):
    """ テーブル本文の1行。ファイル共通の項目は持たせない。
    """

    time: int
    value: float


def run(output_directory: Path):
    """ 同じメタと本文を4形式へ保存し、読み戻したモデルを確認する。
    """
    output_directory.mkdir(parents=True, exist_ok=False)
    from DataManager.storage import Storage
    if Storage.find(output_directory) is None:
        Storage.initialize(output_directory)

    # ファイル全体のメタと各行の値を一つのDocumentへまとめ、全形式へ同じ内容を渡す。
    document = RowsDocument(
        metadata=FileMetadata(version=4, device="A001"),
        rows=[Measurement(time=0, value=1.2), Measurement(time=1, value=1.5)],
    )

    # CSVだけはメタ領域の終わり方を指定する。通常の固定行に加え、例外的な空行・マーカーも比較する。
    csv_formats = {
        "blank.csv": CsvKeyValueHeaderOptions.until_blank_line(),
        "marker.csv": CsvKeyValueHeaderOptions.until_marker('[data]'),
        "fixed.csv": CsvKeyValueHeaderOptions.fixed_rows(2),
    }

    # 区切りの差はSerializerの構成へ閉じ込める。保存・読込の呼び方は変えない。
    for filename in [*csv_formats, "metadata.jsonl"]:
        repository = RowsRepository(
            model=Measurement,
            metadata_model=FileMetadata,
            base_directory=output_directory,
            serializers_by_extension={
                ".csv": CsvSerializer(metadata=csv_formats.get(filename)),
                ".jsonl": JsonlSerializer(),
            },
        )

        # メタ込みで保存・再読する。本文だけのloadではなくload_documentで全体を比較する。
        repository.save_document(filename, document)
        restored = repository.load_document(filename)
        assert restored == document
        print(
            f"{filename}: version={restored.metadata.version}, device={restored.metadata.device}, rows={len(restored.rows)}",
        )


def main():
    """ 既存データを上書きしない保存先を受け取り、比較例を実行する。
    """
    parser = argparse.ArgumentParser(description="CSV・JSONL共通のメタ情報API")
    parser.add_argument("output_directory", type=Path, nargs="?", help="結果を残す出力先")
    with example_output(parser.parse_args().output_directory) as directory:
        run(directory)


if __name__ == "__main__":
    main()
