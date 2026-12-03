""" Repositoryのbytes/str境界で文字コードを決め、形式の解析とは分離する。

通常保存はUTF-8。自動読込はBOMと限定候補を厳密に確認し、異なる解釈を黙って選ばない。
chardetの推定は失敗・曖昧時の診断であり、推定値だけを根拠にデータを採用しない。
"""
import codecs
from typing import Any, cast

import chardet

from DataManager.errors import ConfigurationError, SerializationError


class TextDecodingError(SerializationError):
    """ 自動判定を確定できない。候補を確認し、encodingを明示して再読込する。
    """

    def __init__(self,
        message: str,
        *,
        candidates: tuple[str, ...],
        suggested_encoding: str | None,
        confidence: float,
    ):
        super().__init__(message)
        self.candidates = candidates
        self.suggested_encoding = suggested_encoding
        self.confidence = confidence


def normalize_encoding(encoding: str) -> str:
    """ 文字コード名をPythonの正規名へ揃え、指定ミスをI/O前に検出する。
    """
    try:
        return codecs.lookup(encoding).name
    except LookupError as error:
        raise ConfigurationError(f"未対応の文字コードです: {encoding}") from error


def decode_text(content: bytes, *, encoding: str | None = None, legacy_encoding: str = "utf-8") -> tuple[str, str]:
    """ 原文と採用した文字コードを返す。Noneは自動、明示指定は失敗しても切り替えない。

    自動時はUTF-8・EUC-JP・Serializerの従来設定を候補にする。すべて同じ文字列なら
    一つの解釈として採用し、異なる文字列が複数残ればTextDecodingErrorで選択を求める。
    """
    if encoding is not None:
        selected = normalize_encoding(encoding)
        return content.decode(selected, errors="strict"), selected

    # BOMがある形式は、その識別情報で読む。UTF-32はUTF-16と先頭が重なるため先に調べる。
    for marker, selected in (
        (codecs.BOM_UTF32_LE, "utf-32"),
        (codecs.BOM_UTF32_BE, "utf-32"),
        (codecs.BOM_UTF8, "utf-8-sig"),
        (codecs.BOM_UTF16_LE, "utf-16"),
        (codecs.BOM_UTF16_BE, "utf-16"),
    ):
        if content.startswith(marker):
            return content.decode(selected, errors="strict"), selected

    candidates = tuple(dict.fromkeys(normalize_encoding(name) for name in ("utf-8", "euc_jp", legacy_encoding)))
    decoded: list[tuple[str, str]] = []
    for candidate in candidates:
        try:
            decoded.append((content.decode(candidate, errors="strict"), candidate))
        except UnicodeDecodeError:
            continue
    if decoded and all(text == decoded[0][0] for text, _ in decoded):
        return decoded[0]

    # 数字だけのファイルは上で同じ文字列として扱える。ここへ来るのは解釈の競合かdecode失敗。
    # 推定の信頼度は正しさの保証ではないため、候補とともに呼出側へ渡して明示選択を促す。
    guess = cast(dict[str, Any], chardet.detect(content[:1_048_576]))
    suggested = guess.get("encoding")
    confidence = float(guess.get("confidence") or 0.0)
    suggestion = f" chardet推定={suggested!r}、信頼度={confidence:.2f}。" if suggested else ""
    successful = tuple(candidate for _, candidate in decoded)
    reason = f"異なる文字列として読める候補があります: {', '.join(successful)}。" if decoded else "対応する候補でdecodeできません。"
    raise TextDecodingError(
        f"文字コードを確定できません。{reason}{suggestion} encodingを明示して再読込してください。",
        candidates=successful or candidates,
        suggested_encoding=str(suggested) if suggested else None,
        confidence=confidence,
    )


def encode_text(text: str, *, encoding: str | None = None, legacy_encoding: str = "utf-8") -> bytes:
    """ 通常はUTF-8、互換出力は指定文字コードで保存する。表現不能文字は置換しない。
    """
    # UTF-8 BOMは文字コードの移行ではなく既存の出力書式指定として維持する。
    # EUC-JP等の従来設定は読込候補であり、通常保存はUTF-8へ揃える。
    default = "utf-8-sig" if normalize_encoding(legacy_encoding) == "utf-8-sig" else "utf-8"
    return text.encode(normalize_encoding(default if encoding is None else encoding), errors="strict")
