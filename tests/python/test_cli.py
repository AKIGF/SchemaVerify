# SPDX-License-Identifier: MIT
"""命令行校验、提醒与本地验签。"""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))
from akigf import cli as validate  # noqa: E402

TS = "1787227267215"
SPECIAL = "E_CharacterGachaPoolType_Special"

ARKNIGHTS = {"poolId": "NORM_1", "poolName": "常驻标准寻访", "charId": "char_103_angel", "charName": "能天使",
      "rarity": 5, "isNew": True, "gachaTs": "1770697079082", "pos": 5}
LEGACY = {"ts": 1718000000, "pool": "常驻标准寻访", "chars": [{"name": "红豆", "rarity": 3, "isNew": True}]}
CHAR = {"kind": "draw", "nameText": "秋栗", "poolId": "special_1_4_2", "poolName": "晨星于此闪耀", "poolVersion": None,
        "charId": "chr_0019_karin", "charName": "秋栗", "rarity": 4, "isFree": False, "isNew": False,
        "gachaTs": TS, "seqId": "871"}
GIFT = {"kind": "gift_intel_book", "nameText": "寻访情报书", "poolId": "special_1_4_2", "poolName": "晨星于此闪耀",
        "poolVersion": None, "gachaTs": TS, "seqId": "872"}
WEAPON = {"kind": "draw", "nameText": "寻路者道标", "poolId": "weaponbox_1_6_1", "poolName": "熔铸申领",
          "poolType": "normal", "poolVersion": None, "weaponId": "wpn_lance_0003", "weaponName": "寻路者道标",
          "weaponType": "E_WeaponType_Lance", "rarity": 4, "isNew": False, "gachaTs": TS, "seqId": "60"}


def without(record, *fields):
    return {k: v for k, v in record.items() if k not in fields}


def file(**games):
    return {"info": {"format": "AKIGF", "version": "v1.0", "export_app": "SomeApp", "export_app_version": "1.0.0",
                     "export_timestamp": 1796436000000}, **games}


def account(*records, **fields):
    return {"serverId": "1", "roleId": "1234567890", "list": list(records), **fields}


def signed(doc):
    return {**doc, "signature": {"profile": "AKIGF-RSA-PSS-v1", "provider": "some-service",
                                 "kid": "A" * 43, "value": "A" * 342}}


class CommandLine(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def write(self, name, content):
        path = self.dir / name
        path.write_bytes(content if isinstance(content, bytes) else json.dumps(content).encode())
        return str(path)

    def run_tool(self, tool, *args):
        """在命令行中运行校验器，返回退出码和输出。"""
        output = io.StringIO()
        with mock.patch.object(sys, "argv", [tool.__name__, *args]), \
                contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            return tool.main(), output.getvalue()

    def test_validator(self):
        """JSON Schema 无法检查的文件问题，以及错误的位置和说明。"""
        event = {**CHAR, "record_type": "char"}
        text = json.dumps(file(endfield=[account(event, newField=[7])]))
        broken = file(arknights=[ARKNIGHTS], endfield=[account(
            {**without(event, "seqId"), "rarity": None}, {**event, "record_type": "newtype", "kind": 1}, 5)])
        outer = file(endfield=[without(account(uid="987654321"), "roleId")])
        for name, content, expected in (
            ("合格", text, []),
            ("BOM", "\ufeff" + text, ["带有 BOM"]),
            ("编码", text.replace("SomeApp", "寻访").encode("gbk"), ["不是 UTF-8 编码"]),
            ("键重复", text.replace('"serverId"', '"lang": "zh-cn", "lang": "en-us", "serverId"'), ["重复的键 'lang'"]),
            ("整数写作小数", text.replace('"rarity": 4', '"rarity": 4.0'), []),
            ("整数写成指数形式", text.replace('"rarity": 4', '"rarity": 4e0'), []),
            ("不是整数", text.replace('"rarity": 4', '"rarity": 4.1'), ["endfield.0.list.0.rarity：应为整数"]),
            ("NaN", text.replace("[7]", "[NaN]"), ["不是合法的 JSON"]),
            ("被截断的表情符号", text.replace("SomeApp", "\\ud83d"), ["有不完整的字符"]),
            ("大整数的写法仅作建议", text.replace("[7]", '{"a": [1, 9007199254740992, 9007199254740993], "b": -1e300, "c": -9007199254740993}'), []),
            ("带有凭据的网址仅作提醒", text.replace("[7]", '["https://example.com/gacha?lang=zh-cn&u8_token=SECRET"]'), []),
            ("新字段没有值", text.replace("[7]", 'null, "newText": "", "newList": [null, {"a": ""}]'), []),
            ("嵌套层数过多", text.replace("[7]", "[" * 100000 + "]" * 100000), ["嵌套层数过多"]),
            ("数组", "[]", ["应为对象"]),
            ("其他格式", json.dumps({"info": {"version": "v4.2"}, "endfield": [{"uid": "1", "list": [{}]}]}), ["info.format：应为 AKIGF"]),
            ("未写明 format", text.replace('"format": "AKIGF", ', ""), ["info.format：应为 AKIGF"]),
            ("format 有误", text.replace('"AKIGF"', '"akigf"'), ["info.format：应为 AKIGF"]),
            ("其他主版本", text.replace('"v1.0"', '"v2.0"').replace("gachaTs", "ts"), ["info.version：应为 v1.0 形式的版本号"]),
            ("更高的次版本", text.replace('"v1.0"', '"v1.1"'), []),
            ("签名缺少字段", json.dumps(signed(json.loads(text))).replace('"kid"', '"key"'), ["signature.kid：缺少必填字段"]),
            ("签名写作字符串", json.dumps({**json.loads(text), "signature": "…"}), ["signature：应为对象"]),
            ("未写明服务器", text.replace("serverId", "server"), ["endfield.0.serverId：缺少必填字段"]),
            ("使用 AKEGF 的字段名", text.replace("serverId", "server_id"), ["endfield.0.serverId：缺少必填字段"]),
            ("多处错误", json.dumps(broken), [
                "arknights.0.uid：缺少必填字段", "arknights.0.list：缺少必填字段", "endfield.0.list.0.seqId：缺少必填字段",
                "endfield.0.list.0.rarity：不得写 null", "endfield.0.list.1.kind：应为字符串", "endfield.0.list.2：应为对象"]),
            ("序列号从小到大", json.dumps(file(endfield=[account({**event, "seqId": "999"}, {**event, "seqId": "unknown"}, {**event, "seqId": "1000"})])),
             ["endfield.0：list.2 的 seqId 未小于前面的记录：记录须从新到旧排列，且不得重复"]),
            ("时间从早到晚", json.dumps(file(endfield=[account({**event, "seqId": "unknown", "gachaTs": "1787227260000"}, event)])),
             ["endfield.0：list.1 的 gachaTs 晚于前面的记录：记录须从新到旧排列"]),
            ("明日方舟从旧到新", json.dumps(file(arknights=[{"uid": "1", "list": [ARKNIGHTS, {**ARKNIGHTS, "pos": 6}], "legacy_list": []}])),
             ["arknights.0：list.1 的 (gachaTs, pos) 未小于前面的记录"]),
            ("旧数据从旧到新", json.dumps(file(arknights=[{"uid": "1", "list": [], "legacy_list": [{**LEGACY, "ts": 1717000000}, LEGACY]}])),
             ["arknights.0：legacy_list.1 的 ts 未小于前面的记录"]),
            ("旧数据的 ts 重复", json.dumps(file(arknights=[{"uid": "1", "list": [], "legacy_list": [LEGACY, without(LEGACY, "pool")]}])),
             ["arknights.0：legacy_list.1 的 ts 未小于前面的记录：记录须从新到旧排列，且不得重复"]),
            ("仅有外层的 uid", json.dumps(outer), ["endfield.0.roleId：缺少必填字段，应写入游戏内显示的 UID"]),
        ):
            with self.subTest(name):
                path = self.write("in.json", content if isinstance(content, bytes) else content.encode("utf-8"))
                report = validate.Report()
                validate.load(Path(path), report)
                errors = [f"{where}：{message}" for where, message in report.errors]
                self.assertEqual(len(errors), len(expected), errors)
                for message, error in zip(expected, errors):
                    self.assertIn(message, error)

    def test_credential_values(self):
        """与网页共用同一组字段和值。疑似凭据只作提醒，不影响校验结果。"""
        for case in json.loads((ROOT / "fixtures/credentials-v1.json").read_text(encoding="utf-8")):
            field, value, hint = case["field"], case["value"], case["result"] == "hint"
            with self.subTest(field=field, value=value):
                path = self.write("in.json", file(someapp_data=[{field: value}]))
                report = validate.Report()
                validate.load(Path(path), report)
                self.assertEqual((report.errors, report.credentials), ([], ["someapp_data.0." + field] if hint else []))
                code, output = self.run_tool(validate, path)
                self.assertEqual((code, "SECRET" in output), (0, False), output)
                self.assertEqual("可以保留" in output, not hint, output)

    def test_credentials(self):
        """提醒逐处列出位置，不显示内容。待核对的字段不再提示可以保留。格式有误时，提醒与错误一并列出。"""
        doc = file(token="Bearer SECRET", password="SECRET",
                   endfield=[account(gachaUrl="https://example.com/?token=SECRET", newField=1)])
        wrong = {**doc, "arknights": {}}
        for content, code, message in ((doc, 0, "未定义字段 'newField'：可以保留"), (wrong, 1, "错误 arknights：应为数组\n")):
            with self.subTest(message):
                got, output = self.run_tool(validate, self.write("in.json", content))
                self.assertEqual((got, "SECRET" in output, message in output), (code, False, True), output)
                for where in ("token", "password", "endfield.0.gachaUrl"):
                    self.assertIn(f"提醒 {where}：请核对该字段的用途。如含登录或查询凭据，请在交换前移除。\n", output)
                self.assertEqual(output.count("可以保留"), 1 - code, output)

    def test_hidden_credentials(self):
        """误填到标准字段中的凭据，在统计、主键冲突、取值提醒和签名信息中均须隐去，也不参与公钥查询。"""
        for secret in ("https://example.com/?token=SECRET", "Cookie: name='SECRET'\r\nlang: zh-cn"):
            entry = account({**CHAR, "record_type": "char", "pool_type": secret}, roleId=secret, serverId=secret)
            doc = signed(file(endfield=[entry]))
            doc["signature"]["provider"] = secret
            other = {**doc, "signature": {**doc["signature"], "profile": "other"}}
            for args, content, code, messages in (
                ((), other, 0, ("统计 终末地 （已隐去）/（已隐去）", "serverId '（已隐去）'", "pool_type '（已隐去）'", "签名 由 （已隐去） 签署")),
                ((), doc, 1, ("错误 signature.provider：提供方 ID",)),
                ((), file(endfield=[entry, entry]), 1, ("重复：（已隐去）, （已隐去）",)),
                (("--verify",), doc, 1, ("错误 signature.provider：提供方 ID",)),
            ):
                with self.subTest(args=args, secret=secret), \
                        mock.patch("urllib.request.OpenerDirector.open", side_effect=AssertionError("不应联网")):
                    got, output = self.run_tool(validate, *args, self.write("in.json", content))
                    self.assertEqual((got, "SECRET" in output), (code, False), output)
                    for message in messages:
                        self.assertIn(message, output.replace('"', "'"))

    def test_sensitive_paths_and_duplicates(self):
        key = "https://example.invalid/?token=SECRET"
        for doc in ({key: True}, {"someapp_data": {key: {"token": "SECRET"}}}):
            code, output = self.run_tool(validate, self.write("in.json", file(**doc)))
            self.assertEqual(code, 0)
            self.assertIn("已隐去", output)
            self.assertNotIn("SECRET", output)
            self.assertNotIn("可以保留", output)
        source = json.dumps(file())[:-1] + ',"data":{"token":"SECRET","token":null,"other":1,"other":2}}'
        code, output = self.run_tool(validate, self.write("duplicates.json", source.encode()))
        self.assertEqual(code, 1)
        self.assertIn("重复的键", output)
        self.assertIn("提醒 data.token", output)
        self.assertNotIn("SECRET", output)
        for name in ("some-key", "app.data", "1st", "中文键名", key, "Authorization: Bearer SECRET"):
            with self.subTest(name):
                source = '{"%s":true,"%s":false}' % (name, name)
                code, output = self.run_tool(validate, self.write("repeated-key.json", source.encode()))
                self.assertEqual(code, 1)
                if "SECRET" in name:
                    self.assertIn("同一对象内有重复的键\n", output)
                    self.assertNotIn("SECRET", output)
                else:
                    self.assertIn(f"同一对象内有重复的键 '{name}'", output)
        content = file(**{"app.data": {"token": "SECRET"}, "app": {"data": {"token": "SECRET"}}})
        code, output = self.run_tool(validate, self.write("paths.json", content))
        self.assertEqual(code, 0)
        self.assertIn('提醒 ["app.data"].token', output)
        self.assertIn("提醒 app.data.token", output)

    def test_single_read_and_batch(self):
        example = ROOT / "examples/akigf-v1.0-signed-example.json"
        key = str(ROOT / "examples/keys/akigf-example.json")
        original = Path.read_bytes
        reads = []

        def watch(path):
            reads.append(path)
            return original(path)

        missing = self.dir / "missing.json"
        with mock.patch.object(Path, "read_bytes", watch):
            code, output = self.run_tool(validate, "--key", key, str(missing), str(example))
        self.assertEqual(reads, [missing, example])
        self.assertEqual(code, 1)
        self.assertIn("无法读取", output)
        self.assertIn("与 akigf-example 的本地公钥匹配", output)
        with mock.patch.object(Path, "read_bytes", watch), mock.patch("akigf.signature.verify") as verify:
            code, _ = self.run_tool(validate, "--verify", str(example))
        self.assertEqual(code, 0)
        self.assertEqual(reads, [missing, example, example])
        verify.assert_called_once_with(example.read_bytes(), None)

    def test_limit(self):
        path = self.write("valid.json", file())
        code, output = self.run_tool(validate, "--max", "-1", path)
        self.assertEqual(code, 2)
        self.assertIn("--max 应为非负整数", output)
        code, output = self.run_tool(validate, "--max", "0", path)
        self.assertEqual(code, 0)
        self.assertNotIn("另有", output)

    def test_profile_format_only(self):
        with mock.patch("urllib.request.OpenerDirector.open", side_effect=AssertionError("不应联网")):
            self.assertEqual(self.run_tool(validate, self.write("in.json", signed(file())))[0], 0)
            for name, value in (("kid", "sample"), ("provider", "Invalid Provider"), ("value", "!")):
                doc = signed(file())
                doc["signature"][name] = value
                code, output = self.run_tool(validate, self.write("in.json", doc))
                self.assertEqual(code, 1)
                self.assertIn("错误 signature." + name, output)
                doc["signature"]["profile"] = "future"
                self.assertEqual(self.run_tool(validate, self.write("in.json", doc))[0], 0)

    def test_validator_signature(self):
        """签名默认不作验证；以 --key 指定公钥时，在本地验证，不联网。要求验签而档案不含签名时，报告缺少签名。--key 与 --verify 不能同时指定。"""
        example, plain = (str(ROOT / f"examples/akigf-v1.0-{name}.json") for name in ("signed-example", "example"))
        key = str(ROOT / "examples/keys/akigf-example.json")
        changed = self.write("changed.json", Path(example).read_bytes().replace(b'"rarity": 5', b'"rarity": 4'))
        for args, code, message in (((example,), 0, "通过，AKIGF v1.0 Signed\n"), ((plain,), 0, "通过，AKIGF v1.0\n"),
                                    ((example,), 0, "由 akigf-example 签署，尚未验证"), ((changed,), 0, "尚未验证"),
                                    (("--key", key, example), 0, "与 akigf-example 的本地公钥匹配，未查询 AKIGF 公钥目录及撤销状态"),
                                    (("--key", self.write("null.json", b"null"), example), 2, "公钥文件须为 JSON 对象"),
                                    (("--key", key, "--verify", example), 2, "--key 与 --verify 不能同时指定\n"),
                                    (("--verify", "--key", key, plain), 2, "--key 与 --verify 不能同时指定\n"),
                                    (("--key", key, plain), 1, "错误 signature：缺少签名\n"),
                                    (("--verify", plain), 1, "错误 signature：缺少签名\n"),
                                    (("--key", key, plain, example), 1, "通过，AKIGF v1.0 Signed\n"),
                                    (("--key", key, changed), 1, "错误 signature：未通过验证：签名与内容不符")):
            with self.subTest(args), mock.patch("urllib.request.OpenerDirector.open", side_effect=AssertionError("不应联网")):
                got, output = self.run_tool(validate, *args)
                self.assertEqual((got, message in output), (code, True), output)

    def hints(self, doc):
        report = validate.Report()
        validate.check(validate.load(Path(self.write("in.json", doc)), report), report)
        self.assertEqual(report.errors, [])
        return report.hints

    def test_values(self):
        """已知的官方取值不作提醒；尚未识别的、互相矛盾的须予提醒。"""
        char, weapon = {**CHAR, "record_type": "char", "pool_type": SPECIAL}, {**WEAPON, "record_type": "weapon"}
        doctor = {"uid": "1", "list": [{**ARKNIGHTS, "category": "normal", "pos": 0}]}
        self.assertEqual(self.hints(signed(file(arknights=[doctor], endfield=[account(char, weapon)]))), {})
        whole_seconds = [{**char, "seqId": seq, "gachaTs": f"178722726{seq}000"} for seq in "21"]
        poor = {"record_type": "unknown", "seqId": "unknown", "kind": "unknown", "gachaTs": TS, "poolId": "new_1"}
        for events, expected in (([char], []), (whole_seconds, []), ([poor], ["没有序列号", "没有记录类型", "没有条目类型"]),
                                 ([without(char, "isFree", "pool_type")], ["抽取记录省略了 pool_type", "抽取记录省略了 isFree"])):  # 缺少的信息
            hints = self.hints(file(endfield=[account(*events)]))
            self.assertEqual([message.split("：")[0] for message in hints], expected)
            self.assertEqual({n for n, _ in hints.values()}, {len(events)} if hints else set())
        self.assertIn("抽取记录省略了 isFree：来源提供时应写出，否则抽数可能多算，因为免费寻访不计入保底", hints)
        newer = file(arknights=[doctor])
        newer["info"]["version"] = "v1.1"
        for doc, expected in (
            (newer, "v1.1 高于本工具支持的 v1.0"),
            (file(nextgame=[]), "Akigf 未定义字段 'nextgame'：可以保留，请确认并非拼写错误"),
            (file(endfield=[account(newField=1)]), "EndfieldAccount 未定义字段 'newField'：可以保留"),
            (file(endfield=[account(serverId="9")]), "尚未识别的 serverId '9'"),
            (file(endfield=[account({**GIFT, "record_type": "chars"})]), "尚未识别的 record_type 'chars'"),
            (file(endfield=[account({**char, "kind": "drew"})]), "尚未识别的 kind 'drew'"),
            (file(endfield=[account({**char, "pool_type": "special"})]), "尚未识别的 pool_type 'special'"),
            (file(endfield=[account({**char, "poolId": "standard"})]), "两者不一致"),
            (file(endfield=[account({**weapon, "poolType": "nomal"})]), "尚未识别的 poolType 'nomal'"),
            (file(endfield=[account({**weapon, "weaponType": "E_WeaponType_Lanse"})]), "尚未识别的 weaponType 'E_WeaponType_Lanse'"),
            (file(arknights=[{**doctor, "list": [{**doctor["list"][0], "rarity": 6}]}]), "可能多加了 1"),
            (file(arknights=[{**doctor, "list": [{**doctor["list"][0], "pos": 9, "poolId": "NORM_2"},
                                                 *({**doctor["list"][0], "pos": pos} for pos in range(8, -1, -1))]}]), "poolId 却不一致"),
            (file(arknights=[{**doctor, "list": [{**doctor["list"][0], "gachaTs": ts} for ts in ("1770697080000", "1770697079000")]}]),
             "不推荐将旧数据的秒级时间戳补零后写入 list"),
        ):
            with self.subTest(expected):
                hints = list(self.hints(doc))
                self.assertEqual((len(hints), expected in hints[0]), (1, True), hints)
        for gap in range(-3, 4):  # 新旧接口给出的时间至多相差 2 秒
            hints = self.hints(file(arknights=[{**doctor, "legacy_list": [{**LEGACY, "ts": int(ARKNIGHTS["gachaTs"]) // 1000 + gap}]}]))
            self.assertEqual([*hints], ["list 中有相差 2 秒以内的记录，同一次寻访可能重复写入"] * (abs(gap) < 3))

    def test_legacy_missing_pool(self):
        """旧数据的卡池名称未知时仅作提醒。"""
        message = "旧数据没有卡池名称：来源提供时应写入 pool，否则无法确定所属卡池"
        for event, missing in ((without(LEGACY, "pool"), True), ({**LEGACY, "pool": "unknown"}, True), (LEGACY, False)):
            with self.subTest(pool=event.get("pool")):
                doc = file(arknights=[{"uid": "1", "list": [], "legacy_list": [event]}])
                self.assertEqual(self.hints(doc), {message: [1, "arknights.0.legacy_list.0"]} if missing else {})
                code, output = self.run_tool(validate, self.write("in.json", doc))
                self.assertEqual(code, 0, output)

    def test_arknights_pull_size(self):
        """单抽和完整的十连不作提醒，记录不完整时每次寻访仅提醒一次。"""
        draw = {**ARKNIGHTS, "category": "normal"}
        single = {**draw, "gachaTs": TS, "pos": 0, "poolId": "NORM_2"}
        message = "同一次寻访（gachaTs 相同）的记录不完整：来源完整时，建议一并导出"
        for positions, incomplete in (((0,), False), (range(9, -1, -1), False), ((1, 0), True), (range(8, -1, -1), True),
                                      ((5,), True), ((2, 0), True), ((2, 1), True)):
            with self.subTest(positions=positions):
                records = [single] + [{**draw, "pos": pos} for pos in positions]
                doc = file(arknights=[{"uid": "1", "list": records}])
                self.assertEqual(self.hints(doc), {message: [1, "arknights.0.list.1"]} if incomplete else {})
                code, output = self.run_tool(validate, self.write("in.json", doc))
                self.assertEqual(code, 0, output)
                self.assertEqual(message in output, incomplete)

    def test_statistics(self):
        """抽取、赠礼和未确定的分别统计；尚未识别的 kind 不视为赠礼，也不依 rarity 判断。"""
        char = {**CHAR, "record_type": "char"}
        doc = file(endfield=[account({**char, "seqId": "873"}, {**GIFT, "record_type": "char"}, {**char, "kind": "unknown"},
                                     {**GIFT, "record_type": "char", "seqId": "unknown", "kind": "gift_new"}, {**WEAPON, "record_type": "weapon"},
                                     {**char, "record_type": "unknown", "seqId": "unknown"})])
        report = validate.Report()
        validate.check(validate.load(Path(self.write("in.json", doc)), report), report)
        self.assertEqual((report.errors, report.stats), ([], [
            "统计 终末地 1/1234567890：干员 4 条（抽取 1，赠礼 1，未确定 2），武器 1 条（抽取 1），类型未知 1 条（抽取 1）"]))

    def test_char_gift(self):
        doc = file(endfield=[account({**GIFT, "record_type": "char", "kind": "gift"})])
        code, output = self.run_tool(validate, self.write("gift.json", doc))
        self.assertEqual(code, 0)
        self.assertIn("干员 1 条（赠礼 1）", output)
        self.assertNotIn("尚未识别", output)
        self.assertNotIn("无法确定是否为抽取", output)

    def test_wrong_uid(self):
        """uid 与 roleId 填入同一个号码：格式无误，但须提醒。"""
        for fields, wrong in (({}, False), ({"uid": "987654321"}, False), ({"uid": "1234567890"}, True)):
            with self.subTest(fields):
                hints = self.hints(file(endfield=[account(**fields)]))
                self.assertEqual(any("uid 与 roleId 相同" in message for message in hints), wrong)
