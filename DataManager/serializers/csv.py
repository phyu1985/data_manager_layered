""" 単一種類のモデル・dict一覧を、階層付きの列名でCSVへ対応付ける。
"""
from __future__ import annotations

from collections.abc import Sequence
import csv
from datetime import date, datetime
from decimal import Decimal
from io import StringIO
import re
from types import UnionType
from typing import Any, Union, get_args, get_origin
from uuid import UUID

from pydantic import BaseModel, ValidationError

from DataManager.documents import RowsDocument
from DataManager.errors import ConfigurationError, SerializationError
from DataManager.model_conversion import ModelBinding, ModelValue
from DataManager.serializers.field_paths import flatten_fields, unflatten_fields
from DataManager.serializers.csv_options import CsvHeaderOptions, CsvKeyValueHeaderOptions, CsvOptions
from DataManager.serializers.csv_headers import dump_header_text, split_header


class CsvSerializer:
    """ 文書のヘッダを分離し、共通のCSVテーブル変換でモデル一覧を読み書きする。

    optionsは共通の本文設定。読書きが異なる場合だけread_options / write_optionsで置き換える。
    metadataは可変メタか順序付きヘッダのどちらかを選び、未指定なら普通のCSVになる。
    """

    def __init__(self,
        *,
        options: CsvOptions | None = None,
        metadata: CsvHeaderOptions | CsvKeyValueHeaderOptions | None = None,
        read_options: CsvOptions | None = None,
        write_options: CsvOptions | None = None,
        encoding: str = "utf-8",
    ):
        # 設定値は生成時に確定済み。ここでは読書きの担当だけを接続する。
        common = options or CsvOptions()
        self._read_options = read_options or common
        self._write_options = write_options or common
        self._metadata = metadata
        self._encoding = encoding

    @property
    def encoding(self) -> str:
        return self._encoding

    def validate_model_configuration(self, model_binding: ModelBinding[ModelValue]):
        """ 型判別を持たないCSVへ混在モデルを渡していないか確認する。
        """
        if model_binding.data_mode == "mixed":
            raise ConfigurationError("CSVは単一モデルまたはdict一覧に対応します")

    @staticmethod
    def _validate_columns(columns: Sequence[str], *, field_separator: str):
        """ 読込・保存で同じ列名規則を使い、階層の衝突も値の変換前に検出する。
        """
        if not columns or any(not column.strip() for column in columns) or len(set(columns)) != len(columns):
            raise SerializationError("CSVの列名は空欄・重複のない1個以上を指定してください")

        # 値を入れる前に、親の列aと子の列a.bが共存していないか確認する。
        unflatten_fields(dict.fromkeys(columns), separator=field_separator)

    def _columns_for_empty_models(self,
        model_class: type[Any],
        prefix: str = "",
        *,
        ancestor_models: frozenset[type[Any]] = frozenset(),
    ) -> list[str]:
        """ 空一覧でも決められる固定モデルの列だけを取り出す。
        """
        # 同じ型が親から子へたどる経路に再登場すると、列の展開が終わらない。
        if model_class in ancestor_models:
            raise ConfigurationError("再帰モデルの空CSVには有限のcolumnsを指定してください")
        ancestor_models = ancestor_models | {model_class}

        # 空の表でも、値がある場合と同じ除外設定と出力名で列を組み立てる。
        columns: list[str] = []
        for field_name, field_definition in model_class.model_fields.items():
            if field_definition.exclude is True:
                continue
            output_name = field_name
            if self._write_options.by_alias:
                output_name = field_definition.serialization_alias or field_definition.alias or field_name

            field_path = prefix + output_name
            if self._write_options.field_separator in output_name:
                raise SerializationError(f"階層として曖昧なフィールド名です: {output_name!r}")
            annotation = field_definition.annotation
            # OptionalのNoneだけを外す。list[int]までintと解釈しないよう、Unionに限定する。
            if get_origin(annotation) in (UnionType, Union):
                possible_types = [item for item in get_args(annotation) if item is not type(None)]
                if len(possible_types) == 1:
                    annotation = possible_types[0]

            # 子モデルは型から列をたどれる。キーや長さが値に依存する型には列の指定が必要。
            if isinstance(annotation, type) and issubclass(annotation, BaseModel):
                columns.extend(
                    self._columns_for_empty_models(
                        annotation,
                        field_path + self._write_options.field_separator,
                        ancestor_models=ancestor_models,
                    ),
                )
            elif annotation in (dict, list) or get_args(annotation):
                raise ConfigurationError("可変の階層を持つ空CSVにはcolumnsを指定してください")
            else:
                columns.append(field_path)
        return columns

    def dumps(self, rows: Sequence[ModelValue], model_binding: ModelBinding[ModelValue]) -> str:
        """ 通常のCSVを生成する。メタ付きCSVはsave_documentで明示して保存する。
        """
        if self._metadata is not None:
            raise ConfigurationError("メタ付きCSVの保存はsave_documentを使用してください")

        return self._dump_rows(rows, model_binding)

    def _dump_rows(self, rows: Sequence[ModelValue], model_binding: ModelBinding[ModelValue]) -> str:
        """ 子dictを列へ展開し、セル値と全行の列集合を確認してCSVを生成する。
        """
        self.validate_model_configuration(model_binding)
        flattened_rows: list[dict[str, Any]] = []

        # 子dictはdetails.startのような列へ展開する。空dictと配列は値として残る。
        for row_number, value in enumerate(rows, start=1):
            data = model_binding.to_dict(value, by_alias=self._write_options.by_alias)
            flattened_fields = flatten_fields(data, separator=self._write_options.field_separator)

            # 配列を列・行のどちらにするかは用途で異なるため、推測せず場所を示して止める。
            for field_path, item in flattened_fields.items():
                if item is not None and not isinstance(item, (str, int, float, bool, date, datetime, Decimal, UUID)):
                    raise SerializationError(
                        f"CSVの{row_number}件目、{field_path}: {type(item).__name__}はセルへ保存できません。"
                        "配列・空のdict・任意オブジェクトは、出力用の列・行へ明示的に変換してください。",
                    )
            flattened_rows.append(flattened_fields)

        # 出力列を確定する。列の指定がなければ、後続行にしかないキーも初出順で収める。
        # 行が空なら、単一モデルの型定義から見出しを作る。
        columns = list(self._write_options.columns or ())
        if self._write_options.columns is None:
            columns = list(dict.fromkeys(key for row in flattened_rows for key in row))
            if not rows and model_binding.data_mode == "single":
                columns = self._columns_for_empty_models(model_binding.model_classes[0])

        # 確定した列で、全行の値を漏れなく保存できるか確認する。
        self._validate_columns(columns, field_separator=self._write_options.field_separator)
        if any(set(row) - set(columns) for row in flattened_rows):
            raise SerializationError("指定したCSV列に含まれない値があります")

        # 列順を確定してから、見出しと各行を同じ構成で出力する。
        output = StringIO(newline="")
        # 空白の連続は読取時に一つへまとめるため、空値のある出力では引用して区別する。
        quote_empty = self._write_options.delimiter == " " and any(
            row.get(column) is None or row.get(column) == "" for row in flattened_rows for column in columns
        )
        writer = csv.DictWriter(
            output,
            fieldnames=columns,
            lineterminator="\n",
            delimiter=self._write_options.delimiter,
            quoting=csv.QUOTE_ALL if quote_empty else csv.QUOTE_MINIMAL,
        )
        if self._write_options.header:
            output.write(self._write_options.column_prefix)
            writer.writeheader()
        writer.writerows(flattened_rows)
        return output.getvalue()

    def loads(self, serialized_text: str, model_binding: ModelBinding[ModelValue]) -> list[ModelValue]:
        """ 行だけを返す。メタも利用する場合はloads_documentを使う。
        """
        return self.loads_document(serialized_text, model_binding).rows

    def dumps_document(self,
        rows: Sequence[ModelValue],
        model_binding: ModelBinding[ModelValue],
        *,
        metadata: dict[str, Any],
    ) -> str:
        """ メタと本文を別々に生成して連結する。どちらの失敗でも保存前に止まる。
        """
        # メタ付きの書式にはヘッダの宣言が必要。設定漏れでメタを捨てないよう確認する。
        if self._metadata is None:
            if metadata:
                raise ConfigurationError("CSVメタの保存にはmetadataを構成してください")
            return self._dump_rows(rows, model_binding)
        # 先頭メタと表の本文をそれぞれ生成し、一つのテキストへまとめる。
        header = dump_header_text(metadata, self._metadata, self._write_options.delimiter)
        return header + self._dump_rows(rows, model_binding)

    def loads_document(self,
        serialized_text: str,
        model_binding: ModelBinding[ModelValue],
    ) -> RowsDocument[dict[str, Any], ModelValue]:
        """ ヘッダの境界を決めてから表を読む。版変換や業務値の補完は扱わない。
        """
        metadata: dict[str, Any] = {}
        # 表の設定にある先頭説明を先に取り除く。メタの件数や項目名はここでは判定しない。
        body = self._skip_leading_comments(serialized_text) if self._read_options.read.comment_prefixes else serialized_text
        # メタの境界はヘッダの設定へ委ね、残ったテキストを列名行から読み始める。
        if self._metadata is not None:
            metadata, body = split_header(body, self._metadata, self._read_options.delimiter)
        # ヘッダを除いた本文だけを表として解釈し、同じ読取結果のメタと組にして返す。
        return RowsDocument(metadata=metadata, rows=self._load_rows(body, model_binding))

    def _match_header_line(self, line: str) -> str | None:
        """ 列名部分を前方照合し、付記を除いたCSVの列名宣言を返す。
        """
        options = self._read_options
        header_line = options.read.header_line
        if header_line is None:
            return None
        expected = header_line.strip(" ")
        actual = line.rstrip("\r\n").strip(" ")

        # コメント記号の直後の空白は書式として扱い、#nameと# nameを同じ見出しとする。
        prefix = options.column_prefix.rstrip(" ")
        if prefix:
            if not expected.startswith(prefix) or not actual.startswith(prefix):
                return None
            expected = expected[len(prefix):].lstrip(" ")
            actual = actual[len(prefix):].lstrip(" ")

        # 引用された列名は文字どおりに照合する。空白区切りの列間には最低1空白を要求する。
        parts = re.findall(r'"(?:[^"]|"")*"| +|[^" ]+|"', expected)
        pattern: list[str] = []
        for part in parts:
            if part.startswith('"'):
                pattern.append(re.escape(part))
            elif part.startswith(" "):
                pattern.append(" +" if options.delimiter == " " else " *")
            else:
                literal = re.escape(part)
                if options.delimiter != " ":
                    delimiter = re.escape(options.delimiter)
                    literal = literal.replace(delimiter, " *" + delimiter + " *")
                pattern.append(literal)
        # 一致箇所の後ろに付記があっても、列名として使うのは宣言側の文字列だけ。
        return expected if re.match("".join(pattern), actual) is not None else None

    def _skip_leading_comments(self, serialized_text: str) -> str:
        """ 先頭の説明だけを飛ばす。列名行か最初の非コメント行で止める。
        """
        prefixes = self._read_options.read.comment_prefixes
        stream = StringIO(serialized_text, newline="")
        while True:
            line = stream.readline()
            if not line:
                return ""

            # #付き列名を説明として捨てない。メタが先なら非コメント行で読み飛ばしを終える。
            if self._match_header_line(line) is not None:
                return line + stream.read()
            if not line.strip() or line.lstrip().startswith(prefixes):
                continue
            return line + stream.read()

    def _load_rows(self, serialized_text: str, model_binding: ModelBinding[ModelValue]) -> list[ModelValue]:
        """ 列を階層へ戻し、各行を指定モデルまたはdictへ復元する。
        """
        self.validate_model_configuration(model_binding)
        options = self._read_options
        layout = options.read
        delimiter = options.delimiter

        # 空行の後ろに列名がある既存書式も読めるよう、先頭の空行だけを取り除く。
        stream = StringIO(serialized_text, newline="")
        first = stream.readline()
        while first and not first.strip():
            first = stream.readline()

        # 列名行を照合し、接頭辞や末尾の付記を外して表の読取に備える。
        if layout.header_line is not None:
            matched = self._match_header_line(first)
            if matched is None:
                raise SerializationError("CSVの列名行がheader_lineの列名部分と前方一致しません")
            # 実ファイルの付記は列名へ含めず、宣言した列名で本文を復元する。
            first = matched + "\n"
        elif options.header and first and options.column_prefix:
            if not first.startswith(options.column_prefix):
                raise SerializationError("CSVの列名行にcolumn_prefixがありません")
            first = first[len(options.column_prefix):]

        # 見出しの書式だけを整え、残りは改行も含めてCSVパーサーに渡す。
        # 引用符内の改行を含む行は、パーサーがひとつのレコードとして読む。
        serialized_text = first + stream.read()
        stream = StringIO(serialized_text, newline="")
        reader = csv.reader(
            stream,
            delimiter=delimiter,
            skipinitialspace=options.skipinitialspace or delimiter == " ",
            strict=True,
        )
        try:
            # 列名行の有無と置換設定から、各セルの復元先を一度だけ決める。
            if options.header:
                header = next(reader, None)
                if header is None:
                    return []
                # 指定名はファイル見出しを全面的に置き換える。空欄・不足の見出しも補修できる。
                columns = list(options.columns) if options.columns is not None else header
                if options.columns is None and options.strip_column_names:
                    columns = [name.strip() for name in columns]
            else:
                columns = list(options.columns or ())

            self._validate_columns(columns, field_separator=options.field_separator)

            # 本文の開始位置を控える。区切り線を飛ばせるのは見出し直後の1行だけ。
            restored_values: list[ModelValue] = []
            header_end = stream.tell()
            while True:
                start = stream.tell()
                cells = next(reader, None)
                if cells is None:
                    break

                # パーサーが消費した範囲から元の表記を取る。引用符付きの境界記号は値として扱う。
                raw = serialized_text[start:stream.tell()].strip()
                # 空白区切りでは空白だけの行と、引用した空セル1個の行を元の表記で区別する。
                if not cells or (delimiter == " " and cells == [""] and not raw):
                    continue

                # 区切り線と終端は1物理行の指定。引用符内の改行を含むレコードは本文として進める。
                if "\r" not in raw and "\n" not in raw:
                    separator = layout.header_separator_char
                    if start == header_end and separator is not None and len(raw) >= 2 and raw == separator * len(raw):
                        continue
                    # 終端行は列数が本文と異なってもよいので、列数を照合する前に判定する。
                    marker = layout.body_end_marker
                    if marker is not None and (raw == marker or raw.endswith(delimiter + marker)):
                        break

                # 列数がずれたときは、設定で許可した末尾だけを補正する。
                if options.allow_trailing_empty_columns and len(cells) > len(columns):
                    extras = cells[len(columns):]
                    if all(value == "" for value in extras):
                        cells = cells[:len(columns)]
                elif options.allow_missing_last_column and len(cells) == len(columns) - 1:
                    # 空白区切りなどで末尾が省略されたら、明示された空セルと同じ扱いにする。
                    cells.append("")
                if len(cells) != len(columns):
                    raise SerializationError(f"CSV行{reader.line_num}: 見出しと値の数が異なります")

                # 列数がそろってから値を列に対応させ、階層を戻してモデルへ渡す。
                row_values = {
                    name: None if cell == "" and options.empty_as_none else cell
                    for name, cell in zip(columns, cells)
                }
                data = unflatten_fields(row_values, separator=options.field_separator)
                # フィールドの変換と検証はモデルに委ね、失敗時は入力位置を添える。
                try:
                    restored_values.append(model_binding.restore_value(data))
                except (ValidationError, SerializationError) as error:
                    raise SerializationError(f"CSV行{reader.line_num}: {error}") from error

            return restored_values
        except csv.Error as error:
            raise SerializationError(f"CSV行{reader.line_num}: {error}") from error
