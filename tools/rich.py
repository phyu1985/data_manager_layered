""" デバッグ時に、モデル・配列・コレクションを読みやすく表示する。

    from tools import rich as rich_print

    rich_print.print(data=data, max_list_length=5)
    rich_print.print(rows=rows, expand_all=False)  # 辞書やモデルの一覧を1行にする。
    rich_print.install(model_style="table", show_function=True)
    print(data=data)
    logger.info(rich_print.format_message(data=data))
    rich_print.uninstall()

通常は rich_print.print を使う。組み込みの print を切り替える場合は install を呼ぶ。
Rich がない環境ではプレーンテキストで出力する。NumPy と Pydantic は導入時だけ型別表示を使う。
"""
from __future__ import annotations

import builtins
from collections.abc import Callable, Mapping
from dataclasses import dataclass, fields, is_dataclass, replace
from inspect import formatannotation
from io import StringIO
from itertools import islice
from os.path import basename
import sys
from textwrap import indent
from typing import TYPE_CHECKING, Any, Literal, TextIO, cast

if TYPE_CHECKING:
    from numpy.typing import NDArray
    from pydantic import BaseModel
    from rich.console import RenderableType

try:
    from rich.console import Console
    from rich.highlighter import ReprHighlighter
    from rich.protocol import is_renderable
    from rich.table import Table
    from rich.text import Text
except ImportError:
    Console = None
    ReprHighlighter = None
    is_renderable = None
    Table = None
    Text = None

try:
    import numpy as np
except ImportError:
    np = None

try:
    import pydantic
except ImportError:
    pydantic = None


@dataclass(frozen=True)
class PrintOptions:
    """ 表示形式、省略の上限、呼び出し位置の表示をまとめる。
    """

    # 名前と補足情報。is_verbose=Falseでは位置・宣言型・配列の補足を省く。
    is_verbose: bool = True
    show_function: bool = False
    show_names: bool = True
    location_style: str = "dim cyan"
    model_style: Literal["pretty", "table"] = "pretty"
    declared_type: bool = False

    # コレクションの上限。Noneならその上限を設けない。
    max_list_length: int | None = 5
    max_dict_length: int | None = None
    max_string: int | None = 100
    max_depth: int | None = 4
    # True は階層を改行と字下げで表示し、False はコレクション全体を1行にまとめる。
    expand_all: bool = True
    indent: int = 4

    # 配列は NumPy の省略規則を使う。array_compact=False なら全要素を表示する。
    array_compact: bool = True
    array_threshold: int = 20
    array_edgeitems: int = 3
    array_precision: int = 6
    array_show_shape: bool = True
    array_show_dtype: bool = True


_original_print = builtins.print
_previous_print: Callable[..., None] | None = None
_options = PrintOptions()
_option_names = frozenset(field.name for field in fields(PrintOptions))


def _resolve(options: PrintOptions | None, overrides: dict[str, Any]) -> PrintOptions:
    """ 一時指定を表示設定に重ね、表示を始める前に上限を検証する。
    """
    selected = replace(_options if options is None else options, **overrides)
    if selected.model_style not in ("pretty", "table"):
        raise ValueError("model_style は pretty または table を指定してください")
    for key in ("max_list_length", "max_dict_length", "max_string", "max_depth"):
        value = getattr(selected, key)
        if value is not None and (type(value) is not int or value < 0):
            raise ValueError(f"{key} は0以上の整数または None を指定してください")
    for key in ("indent", "array_threshold", "array_edgeitems", "array_precision"):
        value = getattr(selected, key)
        if type(value) is not int or value < 0:
            raise ValueError(f"{key} は0以上の整数を指定してください")
    return selected


def _split_options(named: dict[str, Any], options: PrintOptions | None) -> PrintOptions:
    """ 設定名だけを取り出し、残りのキーワードを名前付きの表示値として残す。
    """
    return _resolve(options, {key: named.pop(key) for key in named.keys() & _option_names})


def _model_fields(model: BaseModel) -> list[tuple[str, object, str | None]]:
    # 子モデルの型を保つため、表示対象の属性を直接読む。repr=False のフィールドは除く。
    values = [
        (name, getattr(model, name), formatannotation(definition.annotation, base_module=type(model).__module__))
        for name, definition in type(model).model_fields.items()
        if definition.repr
    ]
    # 追加フィールドには宣言型がないので、値だけを表示する。
    result: list[tuple[str, object, str | None]] = list(values)
    if model.model_extra:
        result.extend((name, value, None) for name, value in model.model_extra.items())
    return result


class _ValueFormatter:
    """ 値の階層と省略を管理し、型ごとの表示をプレーンテキストへ組み立てる。
    """

    def __init__(self, options: PrintOptions):
        self._options = options
        self._ancestors: set[int] = set()

    def format(self, value: object, depth: int = 0) -> str:
        """ 現在の階層から値を表示する。循環参照は経路上で検出する。
        """
        options = self._options
        if isinstance(value, str):
            limit = options.max_string
            return repr(value) if limit is None or len(value) <= limit else f"{value[:limit]!r}… (+{len(value) - limit}文字)"
        if np is not None and isinstance(value, np.ndarray):
            return self._format_array(value)

        # 値を取り出す前に深さと循環を確認する。同じ子を別の場所で共有していても両方表示する。
        is_model = pydantic is not None and isinstance(value, pydantic.BaseModel)
        is_data = is_dataclass(value) and not isinstance(value, type)
        if not (is_model or is_data or isinstance(value, (Mapping, list, tuple, set, frozenset))):
            return repr(value)

        label = type(value).__name__
        if id(value) in self._ancestors:
            return f"<{label} 循環参照>"
        if options.max_depth is not None and depth >= options.max_depth:
            return f"{label}(…)"

        self._ancestors.add(id(value))
        try:
            return self._format_children(value, depth + 1)
        finally:
            self._ancestors.remove(id(value))

    def _format_children(self, value: object, depth: int) -> str:
        options = self._options
        label = type(value).__name__
        if pydantic is not None and isinstance(value, pydantic.BaseModel):
            parts = []
            for name, field_value, annotation in _model_fields(value):
                shown = self.format(field_value, depth)
                if options.is_verbose and options.declared_type and annotation is not None:
                    parts.append(f"{name}: {annotation} = {shown}")
                else:
                    parts.append(f"{name}={shown}")
            return self._join(f"{label}(", ")", parts)

        if is_dataclass(value) and not isinstance(value, type):
            parts = [f"{field.name}={self.format(getattr(value, field.name), depth)}" for field in fields(value) if field.repr]
            return self._join(f"{label}(", ")", parts)

        # 辞書やリストは、表示する先頭要素だけを取り出す。
        if isinstance(value, Mapping):
            limit = len(value) if options.max_dict_length is None else options.max_dict_length
            parts = [f"{self.format(key, depth)}: {self.format(item, depth)}" for key, item in islice(value.items(), limit)]
            if len(parts) < len(value):
                parts.append(f"… (+{len(value) - len(parts)}件)")
            return self._join("{", "}", parts)

        if isinstance(value, (list, tuple, set, frozenset)):
            limit = len(value) if options.max_list_length is None else options.max_list_length
            parts = [self.format(item, depth) for item in islice(value, limit)]
            if len(parts) < len(value):
                parts.append(f"… (+{len(value) - len(parts)}件)")
            if isinstance(value, list):
                return self._join("[", "]", parts)
            if isinstance(value, tuple):
                return self._join("(", ")", parts, trailing_comma=len(value) == 1 and limit > 0)
            if isinstance(value, frozenset):
                return self._join("frozenset({", "})", parts) if parts else "frozenset()"
            return self._join("{", "}", parts) if parts else "set()"

        return repr(value)

    def _join(self, opening: str, closing: str, parts: list[str], *, trailing_comma: bool = False) -> str:
        if not parts:
            return opening + closing
        suffix = "," if trailing_comma else ""
        if not self._options.expand_all:
            # 多次元配列などが自分で入れた改行も畳み、親のリストを1行で読める形にする。
            inline = [" ".join(line.strip() for line in part.splitlines() if line.strip()) for part in parts]
            return opening + ", ".join(inline) + suffix + closing

        # 子要素が複数行なら各行を同じ幅だけずらし、親子の対応が追えるようにする。
        body = indent(",\n".join(parts) + suffix, " " * self._options.indent)
        return f"{opening}\n{body}\n{closing}"

    def _format_array(self, value: NDArray[Any]) -> str:
        options = self._options
        assert np is not None
        # 配列をリストへ複製せず、NumPy の精度・端の要素数・省略規則で表示する。
        values = np.array2string(
            value,
            separator=", ",
            threshold=options.array_threshold if options.array_compact else sys.maxsize,
            edgeitems=options.array_edgeitems,
            precision=options.array_precision,
        )
        details = []
        if options.is_verbose and options.array_show_shape:
            details.append(f"shape={value.shape}")
        if options.is_verbose and options.array_show_dtype:
            details.append(f"dtype={value.dtype}")
        # 多次元配列では値と補足情報を行で分け、括弧の対応が追えるようにする。
        if "\n" in values:
            return self._join("array(", ")", [values, *details])
        return "array(" + ", ".join([values, *details]) + ")"


def _location(options: PrintOptions) -> str:
    if not options.is_verbose or not options.show_function:
        return ""
    # この関数と公開関数の2つのフレームを越えて、実際に呼んだ位置を記録する。
    frame = sys._getframe(2)
    return f"{basename(frame.f_code.co_filename)}:{frame.f_lineno} {frame.f_code.co_name}()"


def _render_value(name: str, value: object, options: PrintOptions, formatter: _ValueFormatter) -> RenderableType:
    prefix = f"{name} = " if name and options.show_names else ""
    if (
        options.model_style == "table"
        and options.max_depth != 0
        and Table is not None
        and Text is not None
        and pydantic is not None
        and isinstance(value, pydantic.BaseModel)
    ):
        # 最上位モデルを表にする。内部のモデルと配列は値列の中で階層を保つ。
        table = Table(title=Text(prefix + type(value).__name__), title_justify="left")
        table.add_column("フィールド", style="cyan")
        if options.is_verbose and options.declared_type:
            table.add_column("宣言型")
        table.add_column("値")
        for field_name, field_value, annotation in _model_fields(value):
            row = [Text(field_name)]
            if options.is_verbose and options.declared_type:
                row.append(Text(annotation or "—"))
            row.append(Text(formatter.format(field_value, depth=1)))
            table.add_row(*row)
        return table

    if not prefix and is_renderable is not None and not isinstance(value, str) and is_renderable(value):
        return cast("RenderableType", value)

    # 位置引数の文字列は組み込み print と同じくそのまま出力する。名前付きの値は型が分かる表記を使う。
    if not name and isinstance(value, str):
        return Text(value) if Text is not None else value

    output = prefix + formatter.format(value)
    return ReprHighlighter()(output) if ReprHighlighter is not None else output


def _render_items(
    values: tuple[object, ...],
    named: dict[str, Any],
    options: PrintOptions,
    location: str,
) -> list[RenderableType]:
    formatter = _ValueFormatter(options)
    items: list[RenderableType] = []
    if location:
        items.append(Text(location, style=options.location_style) if Text is not None else location)
    items.extend(_render_value("", value, options, formatter) for value in values)
    items.extend(_render_value(name, value, options, formatter) for name, value in named.items())
    return items


def print(
    *values: object,
    sep: str | None = " ",
    end: str | None = "\n",
    file: TextIO | None = None,
    flush: bool = False,
    options: PrintOptions | None = None,
    **named: Any,
):
    """ 値を整形して出力する。名前付き引数に渡した設定は今回の呼び出しだけに適用する。
    """
    selected = _split_options(named, options)
    location = _location(selected)
    # 文字列だけの print は組み込みの動作を保つ。改行や出力先の指定もそのまま渡す。
    if not named and not location and all(isinstance(value, str) for value in values):
        _original_print(*values, sep=sep, end=end, file=file, flush=flush)
        return

    items = _render_items(values, named, selected, location)
    if Console is None:
        _original_print(*items, sep=sep, end=end, file=file, flush=flush)
        return

    # Rich へは整形済みの Text と Table を渡し、入力の角括弧をマークアップとして扱わない。
    console = Console(file=file)
    console.print(*items, sep=" " if sep is None else sep, end="\n" if end is None else end, soft_wrap=True)
    if flush:
        console.file.flush()


def format_message(
    *values: object,
    options: PrintOptions | None = None,
    **named: Any,
) -> str:
    """ ログなどに渡す、色コードを含まない文字列を作る。
    """
    selected = _split_options(named, options)
    items = _render_items(values, named, selected, _location(selected))
    if Console is None:
        return " ".join(str(item) for item in items)
    if not items:
        return ""

    # 端末へ書かずに同じ表示を取り出す。端末幅に依存しないようログ用の幅を固定する。
    output = StringIO()
    Console(file=output, color_system=None, width=100).print(*items, end="", soft_wrap=True)
    return output.getvalue()


def install(options: PrintOptions | None = None, **overrides: Any):
    """ 表示設定を更新し、組み込みの print からも同じ表示を使えるようにする。
    """
    global _options, _previous_print

    _options = _resolve(options, overrides)
    # 再設定しても復元先を上書きしない。現在の print を元に戻せるように控える。
    if builtins.print is not print:
        _previous_print = builtins.print
        builtins.print = print


def uninstall():
    """ 自分が差し替えた print を元に戻す。
    """
    global _previous_print

    if builtins.print is print and _previous_print is not None:
        builtins.print = _previous_print
    _previous_print = None
