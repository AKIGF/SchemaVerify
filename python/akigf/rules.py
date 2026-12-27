# SPDX-License-Identifier: MIT
"""手工编写的部分：所有模型的基类，以及生成器无法翻译的规则。字段定义位于生成的 v1.py 中。"""

import math
import re
from decimal import Decimal
from typing import Any, Iterable

from pydantic import (
    BaseModel, ConfigDict, SerializationInfo, SerializerFunctionWrapHandler, ValidationError, ValidationInfo,
    field_validator, model_serializer, model_validator,
)
from typing_extensions import Self

from .source import read_json

NULLABLE = {"poolVersion"}  # 可写 null 的字段；生成的类型无法区分「可以省略」与「可以写 null」
RSA_PSS_V1 = "AKIGF-RSA-PSS-v1"
PROVIDER = re.compile(r"[a-z0-9]([a-z0-9-]{0,62}[a-z0-9])?")
FINGERPRINT = re.compile(r"[A-Za-z0-9_-]{42}[AEIMQUYcgkosw048]")
SIGNATURE_VALUE = re.compile(r"[A-Za-z0-9_-]{341}[AQgw]|[A-Za-z0-9_-]{512}|[A-Za-z0-9_-]{682}[AEIMQUYcgkosw048]")


def _check_json_numbers(value: Any) -> None:
    """避免将高精度小数改为字符串，或将非有限数改为 null。"""
    if isinstance(value, Decimal) or (isinstance(value, float) and not math.isfinite(value)):
        raise ValueError("扩展字段中的数值无法原样写入 JSON")
    if isinstance(value, (dict, list)):
        for item in value.values() if isinstance(value, dict) else value:
            _check_json_numbers(item)


class OpenModel(BaseModel):
    """所有模型的基类。

    - 未定义的字段保存在 `model_extra` 中，写出时原样保留。
    - 整数按数值判定，不将字符串或布尔值转为整数。
    - 省略的选填字段读取为 None，写出时仍然省略。
    """

    model_config = ConfigDict(extra="allow", strict=True, serialize_by_alias=True, use_attribute_docstrings=True)

    @classmethod
    def model_validate_json(cls, json_data: str | bytes | bytearray, **kwargs: Any) -> Self:
        """解析前保留重复键和数字的原有精度，沿用 Pydantic 的 ValidationError 接口。"""
        try:
            data = read_json(json_data)
        except (ValueError, RecursionError) as exc:
            raise ValidationError.from_exception_data(cls.__name__, [
                {"type": "json_invalid", "loc": (), "ctx": {"error": str(exc)}},
            ]) from None
        return cls.model_validate(data, **kwargs)

    @field_validator("*", mode="before")
    @classmethod
    def _field_value(cls, value: Any, info: ValidationInfo) -> Any:
        if value is None and info.field_name not in NULLABLE:
            raise ValueError("不得写 null，选填字段没有值时应当省略")
        if isinstance(value, float) and value.is_integer() and cls.model_fields[info.field_name].annotation in (int, int | None):
            return int(value)
        return value

    @field_validator("provider", "kid", "value", check_fields=False)
    @classmethod
    def _signature_format(cls, value: str, info: ValidationInfo) -> str:
        """只核对已知方案的字段格式，无需加载验签依赖。"""
        if info.data.get("profile") == RSA_PSS_V1:
            if info.field_name == "provider" and not PROVIDER.fullmatch(value):
                raise ValueError("提供方 ID 应为 1 至 64 个小写英文字母、数字或连字符，首尾应为字母或数字")
            if info.field_name == "kid" and not FINGERPRINT.fullmatch(value):
                raise ValueError("公钥指纹应为 43 个字符的无填充 Base64url 编码")
            if info.field_name == "value" and not SIGNATURE_VALUE.fullmatch(value):
                raise ValueError("签名值应采用不带填充的 Base64url 编码，长度为 342、512 或 683 个字符")
        return value

    @model_validator(mode="after")
    def _check_rules(self) -> "OpenModel":
        for cls in type(self).__mro__:
            if cls.__name__ in RULES:
                RULES[cls.__name__](self)
        return self

    @model_serializer(mode="wrap")
    def _omit_absent(self, handler: SerializerFunctionWrapHandler, info: SerializationInfo) -> dict[str, Any]:
        data = handler(self)
        if info.mode == "json" and self.model_extra:
            for name, value in self.model_extra.items():
                if name in data:
                    _check_json_numbers(value)
        for name, field in type(self).model_fields.items():
            value, given = getattr(self, name), name in self.model_fields_set
            if (value is None and not (given and name in NULLABLE)) or (value == [] and not given):
                data.pop(field.alias or name, None)
        return data


def _unique(items: Iterable[Any], *fields: str) -> None:
    seen = set()
    for item in items:
        key = tuple(getattr(item, field) for field in fields)
        if key in seen:
            raise ValueError(f"({', '.join(fields)}) 重复：{', '.join(map(str, key))}")
        seen.add(key)


# ---------------------------------------------------------------- JSON Schema 无法表达的规则：不得重复，须从新到旧排列


def _newest_first(name: str, field: str, keys: Iterable[tuple[int, Any]], unique: bool) -> None:
    """检查记录是否从新到旧排列。keys 为各条记录的位置和 field 的值；unique 表示值也不得相同，因此无须另行检查重复。"""
    last = None
    for i, key in keys:
        if last is not None and (key > last or (unique and key == last)):
            raise ValueError(f"{name}.{i} 的 {field} 未小于前面的记录：记录须从新到旧排列，且不得重复" if unique
                             else f"{name}.{i} 的 {field} 晚于前面的记录：记录须从新到旧排列")
        last = key


def _akigf(doc: Any) -> None:
    _unique(doc.arknights, "uid")
    _unique(doc.endfield, "serverId", "roleId")


def _arknights_account(account: Any) -> None:
    _newest_first("list", "(gachaTs, pos)", ((i, (int(e.gachaTs), e.pos)) for i, e in enumerate(account.list_)), unique=True)
    _newest_first("legacy_list", "ts", ((i, e.ts) for i, e in enumerate(account.legacy_list)), unique=False)
    _unique(account.legacy_list, "ts", "pool")


def _endfield_account(account: Any) -> None:
    by_type: dict[str, list] = {}
    for i, event in enumerate(account.list_):
        by_type.setdefault(event.record_type, []).append((i, event))
    for events in by_type.values():
        # 序列号没有前导零，先比较位数，再逐位比较，便不受整数转换的位数限制。
        numbers = ((i, (len(e.seqId), e.seqId)) for i, e in events if e.seqId != "unknown")
        _newest_first("list", "seqId", numbers, unique=True)
        _newest_first("list", "gachaTs", ((i, e.gachaTs) for i, e in events), unique=False)


# ---------------------------------------------------------------- Schema 中已有、但生成器无法翻译的规则


def _signature(signature: Any) -> None:
    if signature.profile == RSA_PSS_V1 and signature.model_extra:
        raise ValueError(f"{RSA_PSS_V1} 的 signature 仅含 profile、provider、kid 和 value")


def _endfield_event(event: Any) -> None:  # EndfieldEvent 的 dependentSchemas
    if event.seq_id_source is not None and event.seqId == "unknown":
        raise ValueError("写有 seq_id_source 时，seqId 不得为 unknown")


def _draw(event: Any, item_id: str, item_name: str) -> None:  # 两个类的 if / then
    if event.kind == "draw" and (event.rarity is None or getattr(event, item_id) is getattr(event, item_name) is None):
        raise ValueError(f"抽取记录必须有星级（rarity 至少为 1），以及 {item_id} 或 {item_name}")


def _endfield_other_event(event: Any) -> None:  # record_type 的 not，以及 if / then
    if event.record_type in ("char", "weapon"):
        raise ValueError(f"record_type 为 {event.record_type} 的记录应使用对应的类")
    if event.record_type == "unknown" and event.seqId != "unknown":
        raise ValueError("record_type 为 unknown 时，seqId 也必须为 unknown")


RULES = {
    "Akigf": _akigf,
    "Signature": _signature,
    "ArknightsAccount": _arknights_account,
    "EndfieldAccount": _endfield_account,
    "EndfieldEvent": _endfield_event,
    "EndfieldCharEvent": lambda event: _draw(event, "charId", "charName"),
    "EndfieldWeaponEvent": lambda event: _draw(event, "weaponId", "weaponName"),
    "EndfieldOtherEvent": _endfield_other_event,
}
