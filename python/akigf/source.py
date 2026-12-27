# SPDX-License-Identifier: MIT
"""模型和命令行共用的 JSON 原文读取逻辑。"""

import json
import re
import sys
from decimal import Decimal, InvalidOperation
from typing import Any, Callable

FieldPath = tuple[str | int, ...]


class _Pairs(list):
    """保留对象中所有键值对，防止后一个同名字段覆盖前一个。"""


def _number(text: str) -> int | float | Decimal:
    # 先按十进制判断是否为整数，避免大整数及小数部分被浮点舍入。
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise ValueError("数字超出可读取的范围") from None
    if not value.is_finite():
        raise ValueError("JSON 数字须为有限数")
    if value == value.to_integral_value():
        # 先检查展开后的长度，避免短指数形式要求分配过大的整数。
        limit = sys.get_int_max_str_digits() if hasattr(sys, "get_int_max_str_digits") else 0
        if value and value.adjusted() >= (limit or max(len(text), 4300)):
            raise ValueError("整数超出本工具可读写的范围")
        return int(value)
    number = float(value)
    # 防止整数字段因浮点舍入而接受小数。
    if number.is_integer():
        return value
    # 双精度数最多需要 17 位有效数字。直接检查系数可避免上下文精度影响判定。
    if Decimal(repr(number)) == value or not any(value.as_tuple().digits[17:]):
        return number
    return value


def read_json(
    source: str | bytes | bytearray,
    visit: Callable[[FieldPath, Any], None] | None = None,
    *,
    parse_float: Callable[[str], int | float | Decimal] = _number,
) -> Any:
    """读取 UTF-8 JSON。报告重复键之前，仍向调用方提供各字段的原始位置。"""
    if not isinstance(source, str):
        source = source.decode("utf-8")
    parsed = json.loads(source, object_pairs_hook=_Pairs, parse_float=parse_float, parse_constant=_number)
    duplicate = None

    def unpack(node: Any, path: FieldPath) -> Any:
        nonlocal duplicate
        if visit is not None:
            visit(path, node)
        if isinstance(node, _Pairs):
            obj = {}
            for key, child in node:
                key.encode("utf-8")  # JSON 转义中可能含有不完整的字符。
                if key in obj and duplicate is None:
                    duplicate = key
                obj[key] = unpack(child, (*path, key))
            return obj
        if isinstance(node, list):
            return [unpack(child, (*path, i)) for i, child in enumerate(node)]
        if isinstance(node, str):
            node.encode("utf-8")
        return node

    data = unpack(parsed, ())
    if duplicate is not None:
        # 键名本身也可能是带有凭据的网址或请求头。
        name = f" {duplicate!r}" if re.fullmatch(r"[\w.-]+", duplicate) else ""
        raise ValueError(f"同一对象内有重复的键{name}")
    return data
