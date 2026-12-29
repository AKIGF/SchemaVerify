# SPDX-License-Identifier: MIT
# 由 datamodel-code-generator 根据 schema/akigf-v1.0.schema.json 生成，不得手工修改。
# 维护步骤见 tests/README.md。生成器未覆盖的规则见 rules.py。

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field
from typing_extensions import TypeAliasType

from .rules import OpenModel

Text = TypeAliasType("Text", Annotated[str, Field(min_length=1)])
"""非空字符串。"""


Millis = TypeAliasType("Millis", Annotated[str, Field(pattern="^[1-9][0-9]{12}$")])
"""Unix 毫秒时间戳，使用 13 位数字组成的字符串。"""


SeqId = TypeAliasType(
    "SeqId", Annotated[str, Field(pattern="^(0|[1-9][0-9]*|unknown)$")]
)
"""官方序列号，使用不带前导零的十进制数字字符串。无法确定时填 unknown。"""


class Info(OpenModel):
    """导出信息。"""

    format: Literal["AKIGF"]
    """格式名称，固定为 AKIGF"""
    version: Annotated[str, Field(pattern="^v1\\.(0|[1-9][0-9]*)$")]
    """格式版本号，采用 v{主版本}.{次版本} 格式，如 v1.0"""
    export_app: Text
    """导出档案的应用名称"""
    export_app_version: Text
    """导出档案的应用版本号"""
    export_timestamp: Annotated[int, Field(ge=1000000000000, le=9999999999999)]
    """导出时间，以毫秒为单位的 Unix 时间戳"""


class Signature(OpenModel):
    """可信在线服务对整份档案的签名。采用 AKIGF-RSA-PSS-v1 时仅允许下列四个必填字段。其他方案的附加字段由相应方案规定。"""

    profile: Text
    """签名方案及版本，本版采用 AKIGF-RSA-PSS-v1"""
    provider: Text
    """由 AKIGF 分配的提供方 ID"""
    kid: Text
    """公钥指纹，用于查询公钥"""
    value: Text
    """签名值"""


class ArknightsEvent(OpenModel):
    """明日方舟寻访记录，每条记录对应一次抽取。"""

    gachaTs: Millis
    """寻访时间，13 位 Unix 毫秒时间戳。同一次十连的时间戳相同"""
    pos: Annotated[int, Field(ge=0)]
    """本次寻访中的抽取位置，从 0 开始。单抽为 0，十连为 0–9"""
    category: Text | None = None
    """卡池分类，如 normal、classic"""
    poolId: Text
    """卡池 ID"""
    poolName: Text | None = None
    """卡池名称"""
    charId: Text
    """干员 ID"""
    charName: Text | None = None
    """干员名称"""
    rarity: Annotated[int, Field(ge=0)]
    """稀有度，从 0 开始。0 表示 1★，5 表示 6★"""
    isNew: bool | None = None
    """是否首次获得。省略表示未知，与 false 含义不同"""


class ArknightsLegacyChar(OpenModel):
    """旧数据中一次寻访获得的一名干员。"""

    name: Text
    """干员名称"""
    rarity: Annotated[int, Field(ge=0)]
    """稀有度，从 0 开始。0 表示 1★，5 表示 6★"""
    isNew: bool | None = None
    """是否首次获得。省略表示未知，与 false 含义不同"""


class EndfieldEvent(OpenModel):
    """终末地各类记录的公共字段。"""

    record_type: Text
    """记录类型，如 char、weapon。类型未知时填 unknown"""
    seqId: SeqId
    """官方序列号。序列号无法确定或 record_type 为 unknown 时，填 unknown，并省略 seq_id_source"""
    seq_id_source: Text | None = None
    """序列号来源。直接使用官方序列号时省略，由批次末号还原时填 batch_end。批次末号按实际抽取顺序确定"""
    kind: Text
    """条目类型，如 draw（抽取）、gift_intel_book（赠礼）。未注明时填 unknown"""
    nameText: Text | None = None
    """条目的显示名称，部分赠礼仅在此字段中注明具体内容"""
    rarity: Annotated[int | None, Field(ge=1)] = None
    """星级，须为正整数，如 6 表示 6★。干员寻访和武库申领的抽取记录（kind 为 draw）必填"""
    isNew: bool | None = None
    """是否首次获得。省略表示未知，与 false 含义不同"""
    gachaTs: Millis
    """寻访或申领时间，13 位 Unix 毫秒时间戳。时间仅精确到秒时，末三位填 000。同一次十连的时间戳相同"""
    poolId: Text
    """卡池 ID"""
    poolName: Text | None = None
    """卡池名称"""
    poolVersion: int | None = None
    """卡池复刻期次。原值为 null 时须保留"""


class EndfieldCharEvent(EndfieldEvent):
    """终末地的干员寻访记录。"""

    record_type: Literal["char"]
    """固定为 char"""
    pool_type: Text | None = None
    """干员卡池类型，如 E_CharacterGachaPoolType_Special"""
    charId: Text | None = None
    """干员 ID。抽取记录至少包含 charId 和 charName 中的一项"""
    charName: Text | None = None
    """干员名称"""
    isFree: bool | None = None
    """是否为免费寻访。省略表示未知，与 false 含义不同"""


class EndfieldWeaponEvent(EndfieldEvent):
    """终末地的武库申领记录。"""

    record_type: Literal["weapon"]
    """固定为 weapon"""
    poolType: Text | None = None
    """武器卡池类型，如 normal、rerun"""
    weaponId: Text | None = None
    """武器 ID。抽取记录至少包含 weaponId 和 weaponName 中的一项"""
    weaponName: Text | None = None
    """武器名称"""
    weaponType: Text | None = None
    """武器类型，如 E_WeaponType_Claymores"""
    giftRewardLabel: Text | None = None
    """赠礼名称"""


class EndfieldOtherEvent(EndfieldEvent):
    """终末地其他类型的记录及类型未知的记录。kind 为 draw 时，星级、物品 ID 和名称仍为选填字段。"""

    record_type: Text
    """游戏新增的记录类型代号。类型未知时填 unknown"""


class ArknightsLegacyEvent(OpenModel):
    """明日方舟旧数据，每条记录对应一次单抽或十连。"""

    ts: Annotated[int, Field(ge=1000000000, le=9999999999)]
    """寻访时间，以秒为单位的 Unix 时间戳"""
    pool: Text | None = None
    """卡池名称。填 unknown 或省略均表示未知"""
    chars: Annotated[list[ArknightsLegacyChar], Field(min_length=1)]
    """本次寻访获得的干员列表，从第 1 抽起依次排列，至少包含一名干员"""


class EndfieldAccount(OpenModel):
    """终末地账号，以 serverId 和 roleId 的组合作为主键。"""

    serverId: Text
    """服务器 ID（1 为国服，2 和 3 为国际服）"""
    roleId: Text
    """游戏内显示的 UID"""
    uid: Text | None = None
    """账号绑定信息中的 uid，可关联多个角色"""
    channelMasterId: int | None = None
    """渠道编号（1 为官服，2 为 B 服，6 为国际服）"""
    lang: Text | None = None
    """记录中各项名称所用的语言，如 zh-cn。省略表示未知"""
    list_: Annotated[
        list[EndfieldCharEvent | EndfieldWeaponEvent | EndfieldOtherEvent],
        Field(alias="list"),
    ]
    """寻访与申领记录。同类记录按时间从新到旧排列。已知的序列号按数值严格递减"""


class ArknightsAccount(OpenModel):
    """明日方舟账号，以 uid 为主键。"""

    uid: Text
    """游戏内显示的 UID"""
    channelMasterId: int | None = None
    """渠道编号（1 为官服，2 为 B 服）"""
    list_: Annotated[list[ArknightsEvent], Field(alias="list")]
    """寻访记录，按时间从新到旧排列"""
    legacy_list: Annotated[list[ArknightsLegacyEvent], Field(validate_default=True)] = (
        []
    )
    """旧数据，按时间从新到旧排列。省略该字段与填写空数组等价"""


class Akigf(OpenModel):
    """AKIGF 档案。每款游戏对应一个顶层键。可按游戏、账号或记录选择导出范围。"""

    info: Info
    """导出信息"""
    signature: Signature | None = None
    """档案签名，仅签名版包含此字段"""
    arknights: Annotated[list[ArknightsAccount], Field(validate_default=True)] = []
    """明日方舟账号列表。省略该字段与填写空数组等价"""
    endfield: Annotated[list[EndfieldAccount], Field(validate_default=True)] = []
    """终末地账号列表。省略该字段与填写空数组等价"""
