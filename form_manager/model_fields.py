""" ドットパスとフィールド型の解釈を、フォーム・エンジン・初期値適用で揃える。

パス探索、Enumコード、型制約に関する規則だけを共有する内部モジュールである。
getattr/setattrを置き換える読書きラッパーや、ルール評価は持たない。
"""
from enum import Enum
from typing import Any, get_args

from pydantic import BaseModel, TypeAdapter


def _resolve_field(root_model: BaseModel, path: str) -> tuple[BaseModel, str]:
    """ settings.thresholdのようなパスから、実際の所有モデルと末尾の項目名を返す。
    """
    *parents, name = path.split(".")
    owner = root_model
    for parent in parents:
        owner = getattr(owner, parent)
        if not isinstance(owner, BaseModel):
            raise ValueError(f"Not a model: {path}")
    if name not in type(owner).model_fields:
        raise ValueError(f"Unknown field: {path}")
    return owner, name


def _collect_paths(root_model: BaseModel, prefix: str = "") -> list[str]:
    """ インスタンス化済みの子モデルをたどり、末端の項目を宣言順に列挙する。
    """
    paths: list[str] = []
    for name in type(root_model).model_fields:
        path = f"{prefix}.{name}" if prefix else name
        value = getattr(root_model, name)
        if isinstance(value, BaseModel):
            paths.extend(_collect_paths(value, path))
        else:
            paths.append(path)
    return paths


def _enum_class(owner: BaseModel, name: str) -> type[Enum] | None:
    """ EnumおよびEnumを含むUnionから、候補と表示名の元になる型を取り出す。
    """
    annotation = type(owner).model_fields[name].annotation
    for candidate in (annotation, *get_args(annotation)):
        if isinstance(candidate, type) and issubclass(candidate, Enum):
            return candidate
    return None


def _value_code(value: Any) -> Any:
    """ Enumを設定・DTOで使うコードへ揃え、通常の値はそのまま返す。
    """
    if isinstance(value, Enum):
        return value.value if isinstance(value.value, (str, int)) else value.name
    return value


def _validate_value(root_model: BaseModel, path: str, value: Any) -> Any:
    """ 入力をフィールドの宣言型へ変換する。候補制限の判定はFormModelが行う。
    """
    owner, name = _resolve_field(root_model, path)
    enum_type = _enum_class(owner, name)
    if enum_type is not None and value is not None:
        # 外部コードとメンバー名の両方を受け、モデル内部にはEnumを戻す。
        for member in enum_type:
            if value == _value_code(member) or value == member.name:
                return member

    # Annotated等の制約も含めて一項目だけを検証する。モデル全体の再生成はしない。
    annotation = type(owner).model_fields[name].rebuild_annotation()
    return TypeAdapter(annotation).validate_python(value)
