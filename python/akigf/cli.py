# SPDX-License-Identifier: MIT
"""AKIGF v1.0 草案的命令行校验器。

    akigf-validate 文件.json [更多文件 ...]
    akigf-validate --key 公钥.json 文件.json
    akigf-validate --verify 文件.json

默认仅检查格式。--key 使用本地公钥，--verify 查询公钥目录，均要求档案包含签名。两者不能同时指定。
提醒不影响校验结果。退出码 0 表示全部通过，1 表示有文件未通过，2 表示用法或环境有误。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from . import (
    Akigf, ArknightsAccount, EndfieldAccount, EndfieldCharEvent, EndfieldOtherEvent, EndfieldWeaponEvent,
    ValidationError,
)
from .rules import OpenModel
from .source import FieldPath, read_json

VERSION = "v1.0"

# 已知的官方取值（附录 A），仅用于提醒，不限制新取值
POOL_ID_PREFIX = {
    "E_CharacterGachaPoolType_Special": ("special_",),
    "E_CharacterGachaPoolType_Standard": ("standard",),
    "E_CharacterGachaPoolType_Rerun": ("rerun_chr_",),
    "E_CharacterGachaPoolType_Joint": ("joint_",),
    "E_CharacterGachaPoolType_Beginner": ("beginner",),
    "normal": ("weaponbox_", "weponbox_"),
    "rerun": ("rerun_wpn_",),
}
KINDS = {
    "char": {"draw", "gift_intel_book", "gift_operator_token", "unknown"},
    "weapon": {"draw", "gift_weapon_box", "gift_weapon", "gift", "unknown"},
}
GIFTS = set().union(*KINDS.values()) - {"draw", "unknown"}
WEAPON_TYPES = {"E_WeaponType_Sword", "E_WeaponType_Claymores", "E_WeaponType_Lance", "E_WeaponType_Pistol",
                "E_WeaponType_Wand"}
SEQ_ID_SOURCES = {"batch_end"}
SERVERS = {"1", "2", "3"}

# 疑似凭据只作提醒，不影响校验结果。与 TypeScript 校验器共用 fixtures/credentials-v1.json 中的样本。
TOKEN_NAME = r"(?:(?:u8|access|refresh|auth|id|session|(?:x[-_]?)?(?:account|role))[-_]?)?token"
CREDENTIAL_NAME = re.compile(rf"(?:{TOKEN_NAME}|cookies?|authorization|password|cred)", re.I | re.ASCII)
CREDENTIAL_PARAM = re.compile(rf"[?&#]{TOKEN_NAME}=[^&#\s]", re.I | re.ASCII)
CREDENTIAL_HEADER = re.compile(
    r"^[ \t]*(?:(?:authorization[ \t]*:[ \t]*)?bearer[ \t]+[a-z0-9._~+/-]+=*[ \t]*\r?$"
    r"|authorization[ \t]*:[ \t]*basic[ \t]+[a-z0-9+/]+=*[ \t]*\r?$"
    r"|x-(?:account|role)-token[ \t]*:[ \t]*\S)",
    re.I | re.M | re.ASCII,
)
COOKIE_HEADER = re.compile(r"^[ \t]*cookie[ \t]*:", re.I | re.M | re.ASCII)

# 官方接口的抽取记录均带有的选填字段；如有缺少，说明来源未予保存
OFFICIAL_FIELDS = {
    "ArknightsEvent": ("category", "poolName", "charName", "isNew"),
    "EndfieldCharEvent": ("pool_type", "poolName", "charId", "charName", "isFree", "isNew"),
    "EndfieldWeaponEvent": ("poolName", "weaponId", "weaponName", "weaponType", "isNew"),
}
# 其中，缺少时会影响统计的字段（推荐实践「信息缺失的影响」）
EFFECTS = {
    "category": "，否则无法判断哪些卡池合并计算保底",
    "pool_type": "，否则无法判断哪些卡池合并计算保底",
    "isFree": "，否则抽数可能多算，因为免费寻访不计入保底",
}

MESSAGES = {
    "missing": "缺少必填字段",
    "string_type": "应为字符串",
    "string_too_short": "不得为空字符串",
    "int_type": "应为整数",
    "bool_type": "应为 true 或 false",
    "list_type": "应为数组",
    "model_type": "应为对象",
    "dict_type": "应为对象",
    "too_short": "不得为空数组",
}
CREDENTIAL = "请核对该字段的用途。如含登录或查询凭据，请在交换前移除。"
NOT_AKIGF = "应为 AKIGF，该文件可能是其他格式"
NOT_V1 = "应为 v1.0 形式的版本号，本工具仅支持主版本 1"
AKEGF = "该文件采用 AKEGF 格式，请提供 AKIGF 档案"
PATTERNS = {
    r"^v1\.(0|[1-9][0-9]*)$": NOT_V1,
    r"^[1-9][0-9]{12}$": "应为 13 位数字的字符串（Unix 毫秒）",
    r"^(0|[1-9][0-9]*|unknown)$": "应为数字字符串（不带前导零）或 unknown",
}
# 终末地的官方绑定信息中有两个号码
ROLE_ID = "应写入游戏内显示的 UID；绑定信息外层的 uid 是另一个号码，不得代替"


class Report:
    def __init__(self) -> None:
        self.errors: list[tuple[str, str]] = []
        self.hints: dict[str, list] = {}  # 提醒内容 -> [次数, 首次出现的位置]
        self.stats: list[str] = []  # 签名和统计
        self.credentials: list[str] = []  # 疑似凭据的位置，逐处提醒
        self.review_paths: set[FieldPath] = set()
        self.hidden: set[str] = set()  # 疑似凭据的内容，输出时隐去

    def hint(self, path: str, message: str) -> None:
        self.hints.setdefault(message, [0, path])[0] += 1

    def mask(self, text: str) -> str:
        """错误、提醒和统计可能引用原值，须隐去其中的疑似凭据。"""
        for value in sorted(self.hidden, key=len, reverse=True):
            text = text.replace(value, "（已隐去）").replace(repr(value)[1:-1], "（已隐去）")
        return text


# ---------------------------------------------------------------- 读取与格式检查


def is_akegf(doc: Any) -> bool:
    """AKEGF 同样有 info.version 和 endfield，但没有 info.format，账号和记录的字段采用下划线写法。"""
    if not isinstance(doc, dict) or not isinstance(doc.get("info"), dict) or "format" in doc["info"]:
        return False
    names: set[str] = set()
    accounts = doc.get("endfield")
    for account in accounts if isinstance(accounts, list) else ():
        if isinstance(account, dict):
            records = account.get("list")
            for obj in (account, *(records if isinstance(records, list) else ())):
                names.update(obj if isinstance(obj, dict) else ())
    return not names.isdisjoint({"server_id", "gacha_ts"})


def explain(loc: tuple, error: dict) -> str:
    kind, ctx = error["type"], error.get("ctx", {})
    if loc == ("info", "format"):
        return NOT_AKIGF
    if kind == "missing" and loc[0] == "endfield" and loc[-1] == "roleId":
        return f"{MESSAGES[kind]}，{ROLE_ID}"
    if kind == "string_pattern_mismatch":
        return PATTERNS.get(ctx.get("pattern"), error["msg"])
    if kind == "value_error":
        return str(ctx.get("error", error["msg"]))
    if kind in ("greater_than_equal", "less_than_equal"):
        sign = {"greater_than_equal": "≥", "less_than_equal": "≤"}[kind]
        return f"数值超出范围，应 {sign} {next(iter(ctx.values()))}"
    return MESSAGES.get(kind, error["msg"])


def collect(exc: ValidationError, doc: dict) -> list[tuple[str, str]]:
    """错误的位置和说明。

    终末地的记录有三个类，Pydantic 会一并报告三个类的错误，因此改用 record_type 对应的类重新检查。
    """
    found: list[tuple[tuple, dict]] = []
    checked = set()
    for error in exc.errors(include_url=False):
        loc = error["loc"]
        if loc[:1] != ("endfield",) or len(loc) < 5:
            found.append((loc, error))
        elif loc[:4] not in checked:
            checked.add(loc[:4])
            record = doc["endfield"][loc[1]]["list"][loc[3]]
            record_type = record.get("record_type") if isinstance(record, dict) else None
            cls = (EndfieldCharEvent if record_type == "char" else
                   EndfieldWeaponEvent if record_type == "weapon" else EndfieldOtherEvent)
            try:
                cls.model_validate(record)
            except ValidationError as inner:
                found += [(loc[:4] + e["loc"], e) for e in inner.errors(include_url=False)]
    return [(".".join(map(str, loc)), explain(loc, error)) for loc, error in found]


def credential_text(value: Any) -> bool:
    return isinstance(value, str) and any(
        pattern.search(value) for pattern in (CREDENTIAL_PARAM, CREDENTIAL_HEADER, COOKIE_HEADER)
    )


def field_path(path: FieldPath, report: Report) -> str:
    """区分字段名中的点号与层级分隔符，不在路径中显示疑似凭据。"""
    out = ""
    for key in path:
        if key in report.hidden:
            out += "[已隐去]"
        elif isinstance(key, int) or re.fullmatch(r"[a-zA-Z_$][a-zA-Z0-9_$-]*", key):
            out += ("." if out else "") + str(key)
        else:
            out += "[" + json.dumps(key, ensure_ascii=False) + "]"
    return out


def check_value(path: FieldPath, value: Any, report: Report) -> None:
    name = path[-1] if path else ""
    hidden_key, hidden_value = credential_text(name), credential_text(value)
    if hidden_key:
        report.hidden.add(name)
    if hidden_value:
        report.hidden.add(value)
    if hidden_key or hidden_value or (isinstance(value, str) and value.strip() and
                                     isinstance(name, str) and CREDENTIAL_NAME.fullmatch(name)):
        report.credentials.append(field_path(path, report) or "文件")
        # 待核对的值可能嵌套在扩展字段内，不能同时提示该字段可以保留。
        report.review_paths.update(path[:i] for i in range(1, len(path) + 1))


def load(path: Path, report: Report, *, verify: bool = False, key: dict | None = None) -> Akigf | None:
    """每份档案只读一次，格式检查和可选的验签使用同一份原文。"""
    try:
        raw = path.read_bytes()
        if raw.startswith(b"\xef\xbb\xbf"):
            report.errors.append(("", "带有 BOM，须去除"))
            raw = raw[3:]
        doc = read_json(raw, lambda where, value: check_value(where, value, report))
    except OSError as exc:
        report.errors.append(("", f"无法读取：{exc.strerror}"))
        return None
    except UnicodeDecodeError:
        report.errors.append(("", "不是 UTF-8 编码"))
        return None
    except UnicodeEncodeError:
        report.errors.append(("", "含有不完整的字符，例如被截断的表情符号"))
        return None
    except ValueError as exc:  # 包括 json.JSONDecodeError
        report.errors.append(("", f"不是合法的 JSON：{exc}"))
        return None
    except RecursionError:
        report.errors.append(("", "嵌套层数过多，无法检查"))
        return None
    try:
        archive = Akigf.model_validate(doc)
    except ValidationError as exc:
        errors = [("", AKEGF)] if is_akegf(doc) else collect(exc, doc)
        report.errors += [error for error in errors if error[1] in (NOT_AKIGF, NOT_V1)][:1] or errors  # 其他格式仅报告这一条
        return None
    if (verify or key is not None) and not report.errors:
        check_signature(archive, raw, key, report)
    return archive


# ---------------------------------------------------------------- 提醒


def note_fields(node: OpenModel, path: FieldPath, report: Report) -> None:
    """未定义的字段，以及仅含空白的字符串。"""
    for name in node.model_extra or {}:
        if (*path, name) not in report.review_paths:
            report.hint(field_path(path, report), f"{type(node).__name__} 未定义字段 {name!r}：可以保留，请确认并非拼写错误")
    for name, field in type(node).model_fields.items():
        value, where = getattr(node, name), (*path, field.alias or name)
        if isinstance(value, str) and not value.strip():
            report.hint(field_path(where, report), "仅含空白字符")
        if isinstance(value, OpenModel):
            note_fields(value, where, report)
        for i, child in enumerate(value if isinstance(value, list) else ()):
            note_fields(child, (*where, i), report)


def note_missing_fields(event: OpenModel, path: str, report: Report) -> None:
    for name in OFFICIAL_FIELDS.get(type(event).__name__, ()):
        if getattr(event, name) is None:
            report.hint(path, f"抽取记录省略了 {name}：来源提供时应写出{EFFECTS.get(name, '')}")


def check_precision(times: set[str], path: str, advice: str, report: Report) -> None:
    """仅凭单个时间，无法判断毫秒部分是否为补入；若所有时间均恰为整秒，则很可能是。"""
    if len(times) > 1 and all(ts.endswith("000") for ts in times):
        report.hint(path, f"所有 gachaTs 均以 000 结尾，来源可能仅精确到秒：{advice}")


def check_arknights(account: ArknightsAccount, base: str, report: Report) -> int:
    counts = Counter(e.gachaTs for e in account.list_)
    first = None
    for i, event in enumerate(account.list_):
        path = f"{base}.list.{i}"
        note_missing_fields(event, path, report)
        if event.rarity > 5:
            report.hint(path, f"rarity 为 {event.rarity}：明日方舟的 rarity 从 0 开始，6★ 为 5，可能多加了 1")
        # 单抽的 pos 为 0，十连为 0 至 9。记录按 pos 降序排列，条数为 2 至 9 或与首条记录的 pos 不符时，即为不完整。
        if first is None or event.gachaTs != first.gachaTs:
            first = event
            if 1 < counts[event.gachaTs] < 10 or counts[event.gachaTs] != event.pos + 1:
                report.hint(path, "同一次寻访（gachaTs 相同）的记录不完整：来源完整时，建议一并导出")
        elif first.poolId != event.poolId:
            report.hint(path, "同一次寻访（gachaTs 相同）的记录，poolId 却不一致")
    check_precision(set(counts), f"{base}.list", "不推荐将旧数据的秒级时间戳补零后写入 list", report)
    legacy = account.legacy_list
    seconds = {int(ts) // 1000 for ts in counts}
    for i, event in enumerate(legacy):
        if event.pool in (None, "unknown"):
            report.hint(f"{base}.legacy_list.{i}", "旧数据没有卡池名称：来源提供时应写入 pool，否则无法确定所属卡池")
        if any(c.rarity > 5 for c in event.chars):
            report.hint(f"{base}.legacy_list.{i}", "chars 中有大于 5 的 rarity：明日方舟的 rarity 从 0 开始，可能多加了 1")
        if any(event.ts + gap in seconds for gap in range(-2, 3)):  # 核对 list 和 legacy_list 中时间相近的记录
            report.hint(f"{base}.legacy_list.{i}", "list 中有相差 2 秒以内的记录，同一次寻访可能重复写入")
    old = f"；旧数据 {len(legacy)} 次寻访，{sum(len(e.chars) for e in legacy)} 抽" if legacy else ""
    report.stats.append(f"统计 明日方舟 {account.uid}：{len(account.list_)} 抽{old}")
    return max([int(e.gachaTs) for e in account.list_] + [e.ts * 1000 for e in legacy], default=0)


def check_endfield(account: EndfieldAccount, base: str, report: Report) -> int:
    if account.serverId not in SERVERS:
        report.hint(base, f"尚未识别的 serverId {account.serverId!r}：可能是新的服务器，也可能填写有误")
    if account.uid == account.roleId:
        report.hint(f"{base}.uid", "uid 与 roleId 相同，其中之一可能填写有误：roleId 是游戏内显示的 UID，uid 位于绑定信息的外层，两者并非同一个号码")
    kinds: dict[str, Counter] = {}
    for i, event in enumerate(account.list_):
        path = f"{base}.list.{i}"
        kind = "抽取" if event.kind == "draw" else "赠礼" if event.kind in GIFTS else "未确定"  # 标准正文 4.6
        kinds.setdefault(event.record_type, Counter())[kind] += 1
        if event.seqId == "unknown":
            report.hint(path, "没有序列号：时间相同的记录，先后只能依据排列的顺序；与其他文件合并时可能重复")
        if event.record_type == "unknown":
            report.hint(path, "没有记录类型：无法判断计入干员还是武器的保底")
        if event.kind == "unknown":
            report.hint(path, "没有条目类型：无法确定是否为抽取，抽数可能不准")
        if event.seq_id_source is not None and event.seq_id_source not in SEQ_ID_SOURCES:
            report.hint(path, f"尚未识别的 seq_id_source {event.seq_id_source!r}")
        known = KINDS.get(event.record_type)
        if known is None:
            if event.record_type != "unknown":
                report.hint(path, f"尚未识别的 record_type {event.record_type!r}：可能是新的记录类型，也可能是拼写错误")
            continue
        if event.kind not in known and event.kind not in GIFTS:
            report.hint(path, f"尚未识别的 kind {event.kind!r}：可能是新的条目类型，也可能是拼写错误；无法确定是否为抽取")
        if event.kind == "draw":
            note_missing_fields(event, path, report)
        if isinstance(event, EndfieldCharEvent):
            check_pool(event.pool_type, "pool_type", "E_CharacterGachaPoolType_", event.poolId, path, report)
        if isinstance(event, EndfieldWeaponEvent):
            check_pool(event.poolType, "poolType", "", event.poolId, path, report)
            if event.weaponType is not None and event.weaponType not in WEAPON_TYPES:
                report.hint(path, f"尚未识别的 weaponType {event.weaponType!r}：可能是新的武器类型，也可能是拼写错误")
    names = {"char": "干员", "weapon": "武器", "unknown": "类型未知"}
    parts = [f"{names.get(record_type, record_type)} {counts.total()} 条（{'，'.join(f'{k} {n}' for k, n in counts.items())}）"
             for record_type, counts in kinds.items()]
    report.stats.append(f"统计 终末地 {account.serverId}/{account.roleId}：{'，'.join(parts) or '没有记录'}")
    return max((int(e.gachaTs) for e in account.list_), default=0)


def check_pool(value, field: str, prefix: str, pool_id: str, path: str, report: Report) -> None:
    if value is None:
        return
    if value not in POOL_ID_PREFIX or not value.startswith(prefix):
        report.hint(path, f"尚未识别的 {field} {value!r}：可能是新的卡池类型，也可能是拼写错误")
    elif not pool_id.startswith(POOL_ID_PREFIX[value]):
        report.hint(path, f"{field} 为 {value!r}，而 poolId 为 {pool_id!r}，两者不一致")


def check(doc: Akigf, report: Report) -> None:
    if doc.info.version != VERSION:
        report.hint("info.version", f"{doc.info.version} 高于本工具支持的 {VERSION}，仅按 {VERSION} 检查")
    note_fields(doc, (), report)
    latest = max([check_arknights(a, f"arknights.{i}", report) for i, a in enumerate(doc.arknights)]
                 + [check_endfield(a, f"endfield.{i}", report) for i, a in enumerate(doc.endfield)], default=0)
    if latest > doc.info.export_timestamp + 86_400_000:
        report.hint("info.export_timestamp", "导出时间早于最新的记录")


# ---------------------------------------------------------------- 签名


def check_signature(doc: Akigf, raw: bytes, key: dict | None, report: Report) -> None:
    """key 为公钥目录返回的内容，省略时联网查询。"""
    from akigf.signature import SignatureError, verify

    if doc.signature is None:
        report.errors.append(("signature", "缺少签名"))
        return
    try:
        verify(raw, key)
        if key is None:
            report.stats.append(f"签名 由 {doc.signature.provider} 签署，验证通过")
        else:
            report.stats.append(f"签名 与 {doc.signature.provider} 的本地公钥匹配，未查询 AKIGF 公钥目录及撤销状态")
    except SignatureError as exc:
        report.errors.append(("signature", f"未通过验证：{exc}"))


# ---------------------------------------------------------------- 命令行


def main() -> int:
    parser = argparse.ArgumentParser(description="AKIGF v1.0（草案）参考校验器")
    parser.add_argument("files", nargs="+", type=Path, help="待校验的 AKIGF 文件")
    parser.add_argument("--verify", action="store_true", help="联网查询公钥，验证签名；不能与 --key 同时指定")
    parser.add_argument("--key", type=Path, help="以本地的公钥文件验证签名，不联网；文件内容与公钥目录返回的 JSON 相同")
    parser.add_argument("--max", type=int, default=30, help="每个文件最多显示的错误和提醒条数（默认 30）")
    args = parser.parse_args()
    if args.max < 0:
        print("--max 应为非负整数", file=sys.stderr)
        return 2
    if args.verify and args.key:
        print("--key 与 --verify 不能同时指定", file=sys.stderr)
        return 2
    key = None
    if args.verify or args.key:
        try:
            import akigf.signature  # noqa: F401
            if args.key:
                key = json.loads(args.key.read_text(encoding="utf-8"))
                if not isinstance(key, dict):
                    raise ValueError("公钥文件须为 JSON 对象")
        except ImportError:
            print('验证签名须另行安装 cryptography，请执行：pip install "cryptography>=42"', file=sys.stderr)
            return 2
        except (OSError, ValueError) as exc:
            print(f"无法读取公钥文件：{exc}", file=sys.stderr)
            return 2

    failed = 0
    for path in args.files:
        report = Report()
        doc = load(path, report, verify=args.verify, key=key)
        if doc is not None:
            check(doc, report)
            if not (args.verify or args.key) and doc.signature is not None:
                report.stats.append(f"签名 由 {doc.signature.provider} 签署，尚未验证；加上 --verify 可联网验证")
        bad = doc is None or bool(report.errors)
        failed += bad
        name = f"，AKIGF {doc.info.version}{'' if doc.signature is None else ' Signed'}" if doc else ""
        lines = [f"{path}：{'未通过' if bad else '通过'}{name}"]
        lines += [f"  错误 {where or '文件'}：{message}" for where, message in report.errors[:args.max]]
        if len(report.errors) > args.max:
            lines.append(f"  ……另有 {len(report.errors) - args.max} 条错误")
        hints = [(where, CREDENTIAL, 1) for where in report.credentials]
        hints += [(where.strip(".") or "文件", message, count) for message, (count, where) in report.hints.items()]
        for where, message, count in hints[:args.max]:
            lines.append(f"  提醒 {where}：{message}" + (f"（共 {count} 处）" if count > 1 else ""))
        if len(hints) > args.max:
            lines.append(f"  ……另有 {len(hints) - args.max} 条提醒")
        lines += [f"  {line}" for line in report.stats]
        print(report.mask("\n".join(lines)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
