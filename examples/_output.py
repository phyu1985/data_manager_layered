""" 出力先を省略した実行例の一時領域を管理する。
"""
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory


@contextmanager
def example_output(path: Path | None) -> Generator[Path, None, None]:
    """ 指定先を引き渡すか、実行中だけ使える未作成の出力先を用意する。
    """
    if path is not None:
        yield path
        return

    # 各例が出力先を作るため、一時フォルダ自体ではなく、まだ存在しない子を渡す。
    with TemporaryDirectory(prefix="dml-") as temporary:
        yield Path(temporary) / "run"
    print("一時出力を削除しました。結果を残すには出力先を指定してください。")
