""" 通常保存と版付き保存で、維持項目がどこへ出力されるかを確認する。
"""
import argparse
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from DataManager import ObjectRepository, YamlDumpOptions, YamlSerializer
from DataManager.settings_versions import create_settings_repository
from examples._output import example_output


class SavedSettings(BaseModel):
    """ 通常のObjectRepositoryでは、維持項目も保存モデルに含める。
    """

    threshold: float
    retained_values: dict[str, Any] = Field(default_factory=dict[str, Any])


def sample_object_repository(directory: Path):
    """ モデル内の維持項目をYAMLへ出力し、編集後も保持されることを確認する。
    """
    # 通常Repositoryはモデル内のretained_valuesも保存する。末尾の配置だけをYAMLへ指定する。
    repository = ObjectRepository(
        model=SavedSettings,
        base_directory=directory,
        serializers_by_extension={
            ".yaml": YamlSerializer(dump_options=YamlDumpOptions(footer_fields=("retained_values",))),
        },
    )
    retained = {"operator_note": "keep this note", "zero": 0, "disabled": False, "empty": None}
    document = SavedSettings(threshold=10, retained_values=retained)
    repository.save("settings.yaml", document)
    restored = repository.load("settings.yaml")
    assert restored.retained_values == retained

    # 処理で使う設定だけを変え、0・False・Noneを含む維持項目が消えないことを確認する。
    restored.threshold = 15
    repository.save("settings.yaml", restored, overwrite=True)
    assert repository.load("settings.yaml") == restored
    text = (directory / "settings.yaml").read_text(encoding="utf-8")
    assert "\n\nretained_values:" in text
    print("ObjectRepository:", directory / "settings.yaml")
    print("  retained_values:", restored.retained_values)


def sample_versioned_object_repository(directory: Path):
    """ 旧版の値を維持項目へ移し、最新版では独立領域、旧版では元のキーへ戻す。
    """
    raw = ObjectRepository(model=dict, base_directory=directory)
    raw.save(
        "source_v2.json",
        {
            "version": 2,
            "threashold": 10,
            "operator_note": "keep this note",
            "draft_flag": "discard",
        },
    )
    original = (directory / "source_v2.json").read_bytes()
    repository = create_settings_repository(directory)

    # upcastが維持対象をretained_valuesへ分け、廃止したdraft_flagは現在版へ持ち込まない。
    document = repository.load("source_v2.json")
    assert document.retained_values == {"operator_note": "keep this note"}
    document.settings.threshold = 15

    repository.save("current_v4.yaml", document)
    current = raw.load("current_v4.yaml")
    assert current["retained_values"] == document.retained_values
    assert "draft_flag" not in current
    assert repository.load("current_v4.yaml") == document
    assert "\n\nretained_values:" in (directory / "current_v4.yaml").read_text(encoding="utf-8")

    # downcastで維持値を旧キーへ戻す。元ファイルのbytesも比較し、別名出力を確認する。
    repository.for_version(2).save("export_v2.yaml", document)
    legacy = raw.load("export_v2.yaml")
    assert legacy == {"version": 2, "threashold": 15.0, "operator_note": "keep this note"}
    assert repository.load("export_v2.yaml").retained_values == document.retained_values
    assert (directory / "source_v2.json").read_bytes() == original
    print("VersionedObjectRepository:", directory / "current_v4.yaml")
    print("  retained_values:", current["retained_values"])
    print("V2 export:", directory / "export_v2.yaml")
    print("  operator_note:", legacy["operator_note"])


def run(directory: Path):
    directory.mkdir(parents=True, exist_ok=False)
    sample_object_repository(directory / "plain")
    sample_versioned_object_repository(directory / "versioned")


def main():
    """ 未作成の出力先で通常保存と版付き保存を実行する。
    """
    parser = argparse.ArgumentParser(description="ObjectRepositoryの維持項目の保存例")
    parser.add_argument("output_directory", type=Path, nargs="?", help="結果を残す出力先")
    with example_output(parser.parse_args().output_directory) as directory:
        run(directory)


if __name__ == "__main__":
    main()
