""" YAMLの別置きテンプレート、Rowsのmeta版変換、属性8行の入出力を追う例。
"""
import argparse
from pathlib import Path


from DataManager import BlockRow, BlockRowsSerializer, BlockRowsOptions, FileService, ObjectRepository, RowsRepository
from DataManager.settings_versions import SettingsDocument, create_settings_repository
from Domain.models import Settings
from examples.extended_formats import Attribute, BlockModel
from examples.versioned_rows import rows_example
from examples._output import example_output


def yaml_example(directory: Path):
    """ 保存先とは別のテンプレートディレクトリを構成し、同じFileServiceで扱う。
    """
    # 出力先とは別の場所に版ごとのテンプレートを置き、コメントと旧綴りを含む見本を用意する。
    templates = directory / "templates"
    templates.mkdir(parents=True)
    (templates / "v4.yaml").write_text(
        "# Current settings\nversion: 4\nthreshold: 0  # Decision level\ngain: 1\ngenerate_output: true\nretained_values: {}\n",
        encoding="utf-8",
    )
    (templates / "v2.yaml").write_text(
        "# Legacy settings\nversion: 2\nthreashold: 0  # Legacy spelling\n",
        encoding="utf-8",
    )

    # Repositoryへテンプレートの場所と版の対応を渡す。FileServiceは保存先だけを固定する。
    repository = create_settings_repository(
        directory / "data",
        template_directory=templates,
        templates_by_version={4: {".yaml": "v4.yaml"}, 2: {".yaml": "v2.yaml"}},
    )
    current = FileService(repository=repository, path="settings.yaml")
    document = SettingsDocument(settings=Settings(threshold=15, gain=2, generate_output=False), retained_values={})
    current.save(document)
    document.settings.threshold = 20
    current.save(document, overwrite=True)
    assert "Decision level" in (directory / "data/settings.yaml").read_text(encoding="utf-8")

    # 同じ現在モデルをV2の別ファイルへ出力し、V2にない項目が含まれないことを確認する。
    legacy = FileService(repository=repository.for_version(2), path="settings_v2.yaml")
    legacy.save(document)
    raw = ObjectRepository(model=dict, base_directory=directory / "data").load("settings_v2.yaml")
    assert raw == {"version": 2, "threashold": 20}
    # 同じRepositoryのJSON出力に、YAMLテンプレートは適用しない。
    current.save_as("settings.json", document)
    assert current.load().settings.generate_output is False

    # V3の欠落値はcastで補完する。V4の明示的なFalseは周囲のファイルの有無で変えない。
    raw_repository = ObjectRepository(model=dict, base_directory=directory / "data")
    raw_repository.save("v3.json", {"version": 3, "threshold": 20, "gain": 2})
    assert repository.load("v3.json").settings.generate_output is True
    artifact = directory / "data/optional_result.txt"
    assert not artifact.exists()
    if current.load().settings.generate_output:
        artifact.write_text("generated", encoding="utf-8")
    assert not artifact.exists()
    artifact.write_text("previous result", encoding="utf-8")
    assert current.load().settings.generate_output is False
    assert repository.load("v3.json").settings.generate_output is True


def blocks_example(directory: Path):
    """ 同名列を属性の所属先へ分け、8行固定のまま読み書きする。
    """
    # 本体の列と属性8行の列を所属先で区別する。同じstart・lengthでも一つの辞書へ混ぜない。
    serializer = BlockRowsSerializer(
        options=BlockRowsOptions(
            delimiter=",",
            rows=(
                BlockRow.root("name", "ch", "start", "length"),
                *(BlockRow.items(
                    "attrs",
                    "name",
                    "value",
                    "start",
                    "length",
                    header=(f"info_name{i + 1}", f"info_value{i + 1}", "start", "length"),
                ) for i in range(8)),
                BlockRow.root("axis_mm", "length_mm"),
            ),
        ),
    )
    repository = RowsRepository(
        model=BlockModel,
        base_directory=directory,
        serializers_by_extension={".txt": serializer},
    )
    file = FileService(repository=repository, path="attributes.txt")
    value = BlockModel(
        name="sample",
        ch=1,
        start=100,
        length=200,
        axis_mm=10,
        length_mm=20,
        attrs=[Attribute(name=f"attr{i + 1}", value=i / 10, start=100 + i, length=2) for i in range(8)],
    )

    # 属性一覧を持つモデルを一レコードとして保存し、同じ階層で復元できることを確認する。
    file.save([value])
    assert file.load() == [value]


def run(directory: Path):
    """ 未作成の出力先で、テンプレートと版変換・属性行の対応を確認する。
    """
    directory.mkdir(parents=True, exist_ok=False)
    yaml_example(directory / "yaml")
    rows_example(directory / "rows")
    blocks_example(directory / "blocks")
    print(f"YAML templates / metadata casts / attribute blocks: {directory.resolve()}")


def main():
    parser = argparse.ArgumentParser(description="版変換・YAMLテンプレート・属性ブロックの例")
    parser.add_argument("output", type=Path, nargs="?", help="結果を残す出力先")
    with example_output(parser.parse_args().output) as directory:
        run(directory)


if __name__ == "__main__":
    main()
