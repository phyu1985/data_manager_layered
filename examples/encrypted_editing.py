""" 暗号化入出力と外部編集を人工データで確認する。実際のメモ帳は起動しない。
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Any

from pydantic import BaseModel

from DataManager import ObjectRepository, RowsDocument, RowsRepository, VersionConverter
from DataManager.accounts import AccountFiles
from DataManager.encryption import FileProtection
from DataManager.storage import Storage
from DataManager.versioning import VersionedObjectRepository, VersionedRowsRepository
from Domain.accounts import UserModel
from UseCase.account_editing import AccountEditor, AccountEditValidationError

DEMO_PASSWORD = "example-only-password"


class Settings(BaseModel):
    version: int = 1
    threshold: float


class Reading(BaseModel):
    name: str
    value: float


class Metadata(BaseModel):
    version: int = 1
    operator: str = "sample"


def sample_repositories(directory: Path):
    """ パスワードを各操作で渡す。同じSerializerで平文・暗号文を扱う。
    """
    objects = ObjectRepository(model=Settings, base_directory=directory, encrypted=True)
    value = Settings(threshold=2.5)
    for name in ("settings.json", "settings.yaml"):
        objects.save(name, value, password=DEMO_PASSWORD)
        assert objects.load(name, password=DEMO_PASSWORD) == value

    rows = RowsRepository(model=Reading, metadata_model=Metadata, base_directory=directory, encrypted=True)
    document = RowsDocument(metadata=Metadata(), rows=[Reading(name="A", value=1)])
    for name in ("readings.jsonl", "readings.yaml"):
        rows.save_document(name, document, password=DEMO_PASSWORD)
        assert rows.load_document(name, password=DEMO_PASSWORD) == document
    csv_rows = RowsRepository(model=Reading, base_directory=directory, encrypted=True)
    csv_rows.save("readings.csv", document.rows, password=DEMO_PASSWORD)
    csv_rows.append("readings.csv", [Reading(name="B", value=2)], password=DEMO_PASSWORD)
    assert len(csv_rows.load("readings.csv", password=DEMO_PASSWORD)) == 2


def upcast(value: dict[str, Any]) -> dict[str, Any]:
    """ V0の版番号を現在版へ進める、項目変更のない最小例。
    """
    return {**value, "version": 1}


def downcast(value: dict[str, Any]) -> dict[str, Any]:
    return {**value, "version": 0}


def sample_versions(directory: Path):
    """ 版変換へパスワードを渡さず、raw Repositoryだけが暗号を処理する。
    """
    converter = VersionConverter(current_version=1, upcasts={0: upcast}, downcasts={1: downcast})
    objects = VersionedObjectRepository.for_model(
        repository=ObjectRepository(model=dict, base_directory=directory, encrypted=True),
        converter=converter,
        model=Settings,
    )
    objects.for_version(0).save("legacy.json", Settings(threshold=3), password=DEMO_PASSWORD)
    assert objects.load("legacy.json", password=DEMO_PASSWORD) == Settings(threshold=3)

    rows = VersionedRowsRepository.for_models(
        repository=RowsRepository(model=dict, base_directory=directory, encrypted=True),
        converter=converter,
        metadata_model=Metadata,
        model_tags={Reading: "reading"},
    )
    rows.save("versioned.jsonl", [Reading(name="C", value=3)], password=DEMO_PASSWORD)
    assert rows.load_document("versioned.jsonl", password=DEMO_PASSWORD).metadata == Metadata()


def sample_external_editing(directory: Path):
    """ 不正な一覧では保存せず、修正した原文を再暗号化する。
    """
    Storage.select(directory)
    accounts = directory / "accounts"
    files = AccountFiles(accounts, encrypted=True)
    files.save([UserModel(user_id="yamada", name="山田 太郎", role="analyst")], password=DEMO_PASSWORD)
    source = accounts / "user.csv"
    original = source.read_bytes()

    with AccountEditor.open(accounts, password=DEMO_PASSWORD, temporary_directory=directory) as editor:
        working_path = editor.path
        editor.path.write_text("user_id,name,role\nyamada,山田 太郎,analyst\nyamada,山田 次郎,analyst\n", encoding="utf-8")
        try:
            editor.apply()
        except AccountEditValidationError:
            assert source.read_bytes() == original
        else:
            raise AssertionError("重複IDを保存してはいけません")

        edit_script = "from pathlib import Path; import sys; Path(sys.argv[1]).write_text('user_id,name,role\\nsato,佐藤 花子,reviewer\\n', encoding='utf-8')"
        process = editor.launch((sys.executable, "-c", edit_script))
        assert process.wait(timeout=30) == 0
        edited_content = editor.path.read_bytes()
        users = editor.apply()
        assert users[0].user_id == "sato"

    assert not working_path.exists()
    plaintext = FileProtection(encrypted=True).decrypt(source.read_bytes(), DEMO_PASSWORD)
    assert plaintext == edited_content
    assert files.load(password=DEMO_PASSWORD)[0].user_id == "sato"


def main():
    parser = argparse.ArgumentParser(description="Object / Rowsの暗号化と外部編集の確認")
    parser.add_argument("directory", type=Path, help="未作成の出力先")
    arguments = parser.parse_args()
    if arguments.directory.exists():
        parser.error("未作成の出力先を指定してください")
    arguments.directory.mkdir(parents=True)
    sample_repositories(arguments.directory)
    sample_versions(arguments.directory)
    sample_external_editing(arguments.directory)
    print("暗号化の読書き・版変換・検証失敗からの再編集・一時ファイル削除を確認しました。")


if __name__ == "__main__":
    main()
