""" フォルダのパスをプロセス内メモリへ登録し、アプリの入出力経路で誤書込みを防ぐ。

register_path_read_onlyが_inputsへ登録し、変更前のguard_path_changeが同じ集合を照合する。
Repositoryの読込はread_only_inputで登録を調べ、管理ファイルを作らない経路を選ぶ。
登録はプロセス終了まで保持する。ファイルへ永続化せず、OS権限や他端末の操作は変更しない。
"""
from collections import Counter
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from threading import Lock


class ReadOnlyInputError(PermissionError):
    """ 参照用として登録された入力フォルダへの変更を拒否する。
    """


# このモジュールを使う同一プロセス内で共有する。参照専用登録の解除処理は設けていない。
_inputs: set[Path] = set()
# guard_path_changeの処理中だけ、変更対象と「配下も対象か」を数える。終了・例外時に減算する。
_writes: Counter[tuple[Path, bool]] = Counter()
# 登録と変更開始の競合を防ぐスレッド間ロック。データ本体や他端末を排他するものではない。
_lock = Lock()


def register_path_read_only(directory: Path):
    """ 既存フォルダの絶対パスを、プロセス内の_inputsへ終了まで登録する。

    登録後はguard_path_changeを通る変更が拒否される。管理ファイルは作らない。
    変更が進行中なら待機せずエラーにする。他端末や直接のファイル操作には適用されない。
    """
    directory = directory.resolve()
    if not directory.is_dir():
        raise NotADirectoryError(f"参照用の入力フォルダがありません: {directory}")

    # 進行中の変更を_writesで調べ、重なる場合は登録を拒否する。完了後の再試行は呼出側が行う。
    # 判定から_inputsへの追加までを一つのロック内で行い、変更開始とのすれ違いを防ぐ。
    with _lock:
        for path, include_descendants in _writes:
            if path.is_relative_to(directory) or (include_descendants and directory.is_relative_to(path)):
                raise ReadOnlyInputError(f"編集中または書込み中のため参照用に登録できません。対象={path} / 入力フォルダ={directory}")
        _inputs.add(directory)


def read_only_input(path: Path) -> Path | None:
    """ メモリ上の_inputsを照合し、対象を含む最も近い登録フォルダを返す。

    未登録ならNoneを返す。Repositoryの読込経路はこの結果で管理ファイルの作成を避ける。
    登録状態を見る処理であり、ここではファイルの読込やOSロックは行わない。
    """
    path = path.resolve()
    with _lock:
        return next((parent for parent in (path, *path.parents) if parent in _inputs), None)


@contextmanager
def guard_path_change(path: Path, *, include_descendants: bool = False) -> Generator[None, None, None]:
    """ 作成・変更の前に_inputsを照合し、参照専用の対象なら処理開始を拒否する。

    許可した変更はwithの間だけ_writesへ記録し、重なる参照専用登録を拒否する。
    終了・例外時には記録を減らす。同じ経路を使わない書込みや他プロセスは保護しない。
    """
    path = path.resolve()
    operation = (path, include_descendants)
    # 対象自身と親の登録を確認する。配下の登録も対象なら、フォルダ丸ごとの変更も拒否する。
    with _lock:
        source = next((parent for parent in (path, *path.parents) if parent in _inputs), None)
        if source is None and include_descendants:
            source = next((directory for directory in sorted(_inputs) if directory.is_relative_to(path)), None)
        if source is not None:
            raise ReadOnlyInputError(f"参照用の入力フォルダは変更できません。対象={path} / 入力フォルダ={source}")
        _writes[operation] += 1

    # 状態の照合・記録後はロックを解放して実処理を渡し、別対象の変更を並行できるようにする。
    try:
        yield
    finally:
        with _lock:
            _writes[operation] -= 1
            if _writes[operation] == 0:
                del _writes[operation]
