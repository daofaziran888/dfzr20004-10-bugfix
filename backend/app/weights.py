"""重量解析：登记表里的重量可能来自表单字符串，也可能是历史数值记录。

约定：
- 无单位或“吨/t”按吨计重；
- “公斤/千克/kg”折算成吨；
- 空值、“待称”“未过磅”等不是 0 吨，而是“重量未知”，必须与有效的 0 吨记录区分开。
"""
from __future__ import annotations

import math
import re
import unicodedata
from decimal import Decimal
from typing import Any

MISSING_WEIGHT_TOKENS = {
    "",
    "-",
    "--",
    "—",
    "/",
    "无",
    "暂无",
    "待称",
    "待称重",
    "待过磅",
    "未称",
    "未称重",
    "未过磅",
    "待计量",
    "未计量",
    "待核",
    "待核验",
    "missing",
    "none",
    "null",
    "n/a",
    "na",
    "tbd",
    "pending",
}

_KG_UNITS = ("公斤", "千克", "kg", "kgs", "kilogram", "kilograms")
_NUMBER_RE = re.compile(r"[-+]?\d+(?:[.,]\d+)?")


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float, Decimal)) and not isinstance(value, bool)


def parse_weight(value: Any) -> int | float | None:
    """把表单/存量重量解析成吨数；无法确定重量时返回 ``None``。

    ``None`` 与 ``0`` 有本质区别：前者表示还没有称重，后者是明确的零吨记录。
    """
    if value is None:
        return None
    if _is_number(value):
        number = float(value)
        if not math.isfinite(number) or number < 0:
            return None
        return _clean_number(number)

    text = unicodedata.normalize("NFKC", str(value)).strip()
    if text.casefold() in MISSING_WEIGHT_TOKENS:
        return None

    # 常见表单写法：4,500、4 500、4，500 吨。统一去掉千分位分隔符。
    compact = re.sub(r"(?<=\d)[,\s，_](?=\d{3}(?:\D|$))", "", text)
    compact = compact.replace(",", "").replace("，", "")
    match = _NUMBER_RE.search(compact)
    if match is None:
        return None
    try:
        number = float(match.group(0))
    except ValueError:
        return None
    if not math.isfinite(number) or number < 0:
        return None

    lowered = compact.casefold()
    if any(unit in lowered for unit in _KG_UNITS):
        number = number / 1000.0
    return _clean_number(number)


def _clean_number(number: float) -> int | float:
    rounded = round(number, 6)
    if rounded.is_integer():
        return int(rounded)
    return rounded


def weight_or_zero(value: Any) -> int | float:
    """聚合时使用：无法确定的重量按 0 计入，但调用方应另行记录待称数量。"""
    parsed = parse_weight(value)
    return 0 if parsed is None else parsed


def is_missing_weight(value: Any) -> bool:
    return parse_weight(value) is None


def format_weight(value: Any) -> str:
    parsed = parse_weight(value)
    if parsed is None:
        return "待称"
    if isinstance(parsed, float):
        return f"{parsed:g}"
    return str(parsed)


def normalize_field(entry: dict[str, Any], field: str) -> int | float | None:
    """把记录中的重量字段就地规整为吨数，返回解析结果。"""
    if field not in entry:
        return None
    parsed = parse_weight(entry.get(field))
    entry[field] = parsed
    return parsed
