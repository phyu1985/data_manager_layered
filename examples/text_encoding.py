""" 旧EUC-JPのCSVを自動読込し、同じV0書式をUTF-8/EUC-JPで出力する。
"""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from DataManager import (
    CsvHeaderField,
    CsvHeaderOptions,
    CsvOptions,
    CsvSerializer,
    JsonlSerializer,
    RowsFunctionCodec,
    RowsRepository,
    VersionConverter,
    VersionedRowsRepository,
)
from DataManager.text_encoding import TextDecodingError, decode_text
from examples.versioned_csv import decode, downcast, encode, upcast


def run(directory: Path):
    """ 架空の旧ファイルを作り、文字コードとファイル版を独立に選ぶ。
    """
    directory.mkdir(parents=True, exist_ok=False)
    source = directory / "source_v0.csv"
    text = "version 0\ncount: 1\n#id;name;value\n1;測定値;3\n"
    source.write_bytes(text.encode("euc_jp"))
    original = source.read_bytes()

    # CSVの文法とV0↔V1のcastは既存例を使う。encodingの判定はRepositoryのbytes境界で行う。
    serializer = CsvSerializer(
        options=CsvOptions(delimiter=";", column_prefix="#", strip_column_names=True),
        metadata=CsvHeaderOptions(fields=(CsvHeaderField.whitespace("version"), CsvHeaderField.separated("count"))),
        encoding="euc_jp",
    )
    repository = VersionedRowsRepository(
        repository=RowsRepository[dict[str, Any]](
            model=dict,
            base_directory=directory,
            serializers_by_extension={
                ".csv": serializer,
                ".jsonl": JsonlSerializer.for_dict(document_models=("Reading",)),
            },
        ),
        converter=VersionConverter(current_version=1, upcasts={0: upcast}, downcasts={1: downcast}),
        codec=RowsFunctionCodec(decode_current=decode, encode_current=encode),
        read_version=lambda metadata: int(metadata.get("version", 0)),
    )
    document = repository.load_document(source.name)
    assert document.rows[0].label == "測定値"
    print("EUC-JPの旧V0を自動判定 → 現在のV1モデルへcast")

    # 文法はどちらもV0。通常保存だけUTF-8へ揃え、旧システム向けに限ってEUC-JPを指定する。
    legacy = repository.for_version(0)
    legacy.save_document("export_v0_utf8.csv", document)
    legacy.save_document("export_v0_euc.csv", document, encoding="euc_jp")
    repository.save_document("current_v1.jsonl", document)
    assert legacy.load_document("export_v0_utf8.csv") == document
    assert legacy.load_document("export_v0_euc.csv", encoding="euc_jp") == document
    assert repository.load_document("current_v1.jsonl") == document
    assert (directory / "export_v0_utf8.csv").read_bytes() != (directory / "export_v0_euc.csv").read_bytes()
    assert source.read_bytes() == original
    print("同じV0書式をUTF-8/EUC-JPで別名保存。元ファイルは維持")

    # decode成功だけでは確定しない例。chardetの推定を表示し、選択の根拠を呼出側へ返す。
    try:
        decode_text(b"\xc2\xa2")
    except TextDecodingError as error:
        print(f"解釈が割れる入力は停止: {error}")
        assert error.candidates
    else:
        raise AssertionError("曖昧な文字コードを自動確定しました")
    print(f"出力先: {directory}")


def main():
    """ --outputの指定時だけ結果を残し、通常は一時フォルダで完結する。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="新規の出力フォルダ。既存フォルダには出力しない")
    arguments = parser.parse_args()
    if arguments.output is not None:
        run(arguments.output)
    else:
        with TemporaryDirectory(prefix="encoding-example-") as temporary:
            run(Path(temporary) / "output")


if __name__ == "__main__":
    main()
