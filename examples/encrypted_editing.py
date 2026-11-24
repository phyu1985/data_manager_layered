""" 暗号化入出力と外部編集を人工データで確認する。実際のメモ帳は起動しない。
"""
from __future__ import annotations

import argparse
from pathlib import Path
import stat
import sys
from typing import Any

from pydantic import BaseModel

from DataManager import ObjectRepository, RowsDocument, RowsRepository, VersionConverter
from DataManager.accounts import AccountFiles
from DataManager.encryption import FileProtection
from DataManager.external_editing import ExternalEditConflictError
from DataManager.storage import Storage
from DataManager.versioning import VersionedObjectRepository, VersionedRowsRepository
from Domain.accounts import UserModel
from UseCase.account_editing import AccountEditor, AccountEditValidationError
from UseCase.external_editing import ExternalEditValidationError, edit_rows, edit_text, view_rows, view_text
from examples._output import example_output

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
    # 暗号化はRepositoryの構成で固定し、パスワードは操作ごとに渡す。モデルへ保存しない。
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

    # CSVの追記は全件置換のappendを使う。暗号文の末尾へ平文を直接追加しない。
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

    # raw側だけを暗号化対応にし、VersionedRepositoryには同じパスワードを中継させる。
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

    # 版付きの外部編集も現在モデルまで検証する。参照用のview_rowsは保存操作を持たない。
    with edit_rows(rows, "versioned.jsonl", password=DEMO_PASSWORD) as editor:
        raw = editor.path.read_bytes().replace(b'"C"', b'"D"')
        editor.path.write_bytes(raw)
        assert editor.apply().rows == [Reading(name="D", value=3)]
    with view_rows(rows, "versioned.jsonl", password=DEMO_PASSWORD) as viewer:
        assert viewer.path.read_bytes() == raw


def sample_external_editing(directory: Path):
    """ 不正な一覧では保存せず、修正した原文を再暗号化する。
    """
    Storage.select(directory)
    accounts = directory / "accounts"
    files = AccountFiles(accounts, encrypted=True)
    files.save([UserModel(user_id="yamada", name="山田 太郎", role="analyst")], password=DEMO_PASSWORD)
    source = accounts / "user.csv"
    original = source.read_bytes()

    # ここから外部編集の寿命。復号した一時CSVを用意し、with終了時に削除して権利を解放する。
    with AccountEditor.open(accounts, password=DEMO_PASSWORD, temporary_directory=directory) as editor:
        working_path = editor.path

        # 重複IDを意図的に作り、検証エラーでも元の暗号文が更新されないことを確認する。
        editor.path.write_text("user_id,name,role\nyamada,山田 太郎,analyst\nyamada,山田 次郎,analyst\n", encoding="utf-8")
        try:
            editor.apply()
        except AccountEditValidationError:
            assert source.read_bytes() == original
        else:
            raise AssertionError("重複IDを保存してはいけません")

        # メモ帳の代わりに別プロセスでCSVを修正する。実エディタの起動や自動終了待ちの例ではない。
        edit_script = "from pathlib import Path; import sys; Path(sys.argv[1]).write_text('user_id,name,role\\nsato,佐藤 花子,reviewer\\n', encoding='utf-8')"
        process = editor.launch((sys.executable, "-c", edit_script))
        assert process.wait(timeout=30) == 0

        # 検証済みの原文を再暗号化するため、改行を含むbytesを控えて保存後の内容と比較する。
        edited_content = editor.path.read_bytes()
        users = editor.apply()
        assert users[0].user_id == "sato"

    assert not working_path.exists()
    plaintext = FileProtection(encrypted=True).decrypt(source.read_bytes(), DEMO_PASSWORD)
    assert plaintext == edited_content
    assert files.load(password=DEMO_PASSWORD)[0].user_id == "sato"


def sample_rows_editing(directory: Path):
    """ CSVとYAMLを共通の操作で開き、行・メタを検証する。
    """
    csv_rows = RowsRepository(model=Reading, base_directory=directory, encrypted=True)
    source = directory / "readings.csv"
    original = source.read_bytes()

    # 編集と読取専用参照を同じ原本から開く。参照用の一時ファイルは書込不可にする。
    with edit_rows(csv_rows, source.name, password=DEMO_PASSWORD) as editor:
        with view_rows(csv_rows, source.name, password=DEMO_PASSWORD) as viewer:
            view_path = viewer.path
            assert not (view_path.stat().st_mode & stat.S_IWUSR)
            assert view_path.read_bytes() != original

        # 型に合わない値を入れ、検証に失敗したら同じ一時CSVで修正を続けられることを確認する。
        editor.path.write_bytes(b"name,value\nA,invalid\n")
        try:
            editor.apply()
        except ExternalEditValidationError:
            assert source.read_bytes() == original
        else:
            raise AssertionError("入力モデルに合わない行を保存してはいけません")

        editor.path.write_bytes(b"name,value\r\nB,4\r\n")
        assert editor.apply().rows == [Reading(name="B", value=4)]

    assert not view_path.exists()
    assert csv_rows.load(source.name, password=DEMO_PASSWORD) == [Reading(name="B", value=4)]

    # メタ付きYAMLでも同じ外部編集APIを使う。モデルのdumpではなく編集したコメント込みの原文を残す。
    yaml_rows = RowsRepository(model=Reading, metadata_model=Metadata, base_directory=directory, encrypted=True)
    with edit_rows(yaml_rows, "readings.yaml", password=DEMO_PASSWORD) as editor:
        raw = editor.path.read_bytes() + b"# editor comment\n"
        editor.path.write_bytes(raw)
        assert editor.apply().metadata == Metadata()
    with view_rows(yaml_rows, "readings.yaml", password=DEMO_PASSWORD) as viewer:
        assert viewer.path.read_bytes() == raw


def sample_text_editing(directory: Path):
    """ テキスト原文の反映と参照、編集中の外部更新を確認する。
    """
    source = directory / "notes.txt"
    source.write_bytes(b"original\n")
    updated = "作業メモ\r\n"

    # 通常テキストは指定した文字コードで検証し、BOMや改行を変えずに反映する。
    with edit_text(source, encoding="utf-8-sig") as editor:
        editor.path.write_bytes(updated.encode("utf-8-sig"))
        assert editor.apply() == updated

    with view_text(source) as viewer:
        view_path = viewer.path
        assert view_path.read_bytes() == updated.encode("utf-8-sig")

    assert not view_path.exists()
    with edit_text(source) as editor:
        editor.path.write_bytes(b"pending\n")

        # 編集中に原本が外部更新された状況を作る。編集前の内容で新しい原本を上書きしない。
        source.write_bytes(b"changed elsewhere\n")
        try:
            editor.apply()
        except ExternalEditConflictError:
            assert source.read_bytes() == b"changed elsewhere\n"
        else:
            raise AssertionError("外部で更新された原本を上書きしてはいけません")


def main():
    parser = argparse.ArgumentParser(description="Object / Rowsの暗号化と外部編集の確認")
    parser.add_argument("directory", type=Path, nargs="?", help="結果を残す新規出力先")
    arguments = parser.parse_args()
    with example_output(arguments.directory) as directory:
        if directory.exists():
            parser.error("未作成の出力先を指定してください")
        directory.mkdir(parents=True)
        sample_repositories(directory)
        sample_versions(directory)
        sample_text_editing(directory)
        sample_external_editing(directory)
        sample_rows_editing(directory)
        print("暗号化の読書き・版変換・Rowsとテキストの外部編集・読み取り専用参照を確認しました。")


if __name__ == "__main__":
    main()
