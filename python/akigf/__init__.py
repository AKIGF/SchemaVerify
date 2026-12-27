# SPDX-License-Identifier: MIT
"""AKIGF v1.0 和 AKIGF v1.0 Signed 的 Python 参考实现。

    from akigf import Akigf

    data = Akigf.model_validate_json(text)  # 读取并检查
    text = data.model_dump_json(indent=2)   # 写出，未定义的字段原样保留

- v1.py：由 schema/akigf-v1.0.schema.json 生成的模型，不得手工修改。
- rules.py：手工编写的基类和规则。
- source.py：读取 JSON 原文，供模型和命令行共用。
- signature.py：签名和验证，须另行安装 cryptography。
"""

from pydantic import ValidationError

from .v1 import (
    Akigf,
    ArknightsAccount,
    ArknightsEvent,
    ArknightsLegacyChar,
    ArknightsLegacyEvent,
    EndfieldAccount,
    EndfieldCharEvent,
    EndfieldEvent,
    EndfieldOtherEvent,
    EndfieldWeaponEvent,
    Info,
    Signature,
)

__all__ = [
    "Akigf", "Info", "Signature", "ValidationError",
    "ArknightsAccount", "ArknightsEvent", "ArknightsLegacyChar", "ArknightsLegacyEvent",
    "EndfieldAccount", "EndfieldCharEvent", "EndfieldEvent", "EndfieldOtherEvent", "EndfieldWeaponEvent",
]
