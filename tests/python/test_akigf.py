# SPDX-License-Identifier: MIT
"""JSON Schema 和 Python 参考实现的测试。运行方法见 tests/README.md。"""

import copy
import importlib.util
import json
import random
import re
import subprocess
import sys
import unittest
from decimal import Decimal
from pathlib import Path

from jsonschema import Draft202012Validator, ValidationError, validators

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))
import akigf  # noqa: E402


def load(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def pattern(validator, regex, instance, schema):
    """按 JSON Schema 规定的 ECMAScript 语义匹配：$ 仅匹配末尾。Python 的 $ 还会匹配末尾换行符之前的位置。"""
    if validator.is_type(instance, "string") and not re.search(re.sub(r"\$$", r"\\Z", regex), instance):
        yield ValidationError(f"{instance!r} 不符合 {regex}")


SCHEMA = load("schema/akigf-v1.0.schema.json")
Validator = validators.extend(Draft202012Validator, {"pattern": pattern})


def schema_accepts(name, value):
    target = SCHEMA if name == "Akigf" else {"$ref": f"#/$defs/{name}", "$defs": SCHEMA["$defs"]}
    return Validator(target).is_valid(value)


def read(name, value):
    """以参考实现读取；不合格时返回 None。"""
    try:
        return getattr(akigf, name).model_validate_json(json.dumps(value))
    except akigf.ValidationError:
        return None


class Cases(unittest.TestCase):
    def test_schema_is_valid(self):
        Draft202012Validator.check_schema(SCHEMA)

    def test_cases(self):
        for group in load("fixtures/cases-v1.json")["groups"]:
            for case in group["cases"]:
                value = case.get("data", {k: v for k, v in {**group["base"], **case.get("set", {})}.items()
                                          if k not in case.get("remove", ())})
                with self.subTest(f"{group['class']}：{case['name']}"):
                    self.assertEqual(schema_accepts(group["class"], value), case.get("schema_valid", case["valid"]))
                    model = read(group["class"], value)
                    self.assertEqual(model is not None, case["valid"])
                    if model is not None:
                        self.assertEqual(json.loads(model.model_dump_json()), value, "写出的内容应与读入的相同")

    def test_examples(self):
        files = list((ROOT / "examples").glob("*.json"))
        files.extend((ROOT / "fixtures").glob("*/*.json"))
        for path in sorted(files):
            value, valid = load(path), path.parent.name != "invalid"
            with self.subTest(path.name):
                model = read("Akigf", value)
                self.assertEqual(model is not None, valid)
                if valid:
                    self.assertTrue(schema_accepts("Akigf", value))
                    self.assertEqual(json.loads(model.model_dump_json()), value, "写出的内容应与读入的相同")

    def test_integer_tokens(self):
        source = '{"uid":"1","list":[],"channelMasterId":%s}'
        for case in load("fixtures/integers-v1.json"):
            token = case["token"]
            with self.subTest(token):
                if case["integer"]:
                    model = akigf.ArknightsAccount.model_validate_json(source % token)
                    self.assertIs(type(model.channelMasterId), int)
                else:
                    with self.assertRaises(akigf.ValidationError):
                        akigf.ArknightsAccount.model_validate_json(source % token)
        obj = {"uid": "1", "list": [], "channelMasterId": 6.0}
        self.assertEqual(akigf.ArknightsAccount.model_validate(obj).channelMasterId, 6)
        for value in (True, "6", 6.5):
            with self.assertRaises(akigf.ValidationError):
                akigf.ArknightsAccount.model_validate({**obj, "channelMasterId": value})

    def test_raw_json(self):
        """直接读取 JSON 时，模型和命令行都应在合并字段或丢失数值之前报错。"""
        source = json.dumps({"info": load("examples/akigf-v1.0-example.json")["info"]})[:-1]
        for extra in ('"data":{"a":1,"\\u0061":2}', '"data":NaN', '"x":Infinity', '"x":-Infinity',
                      '"x":"\\ud800"', '"x":1e999999999'):
            with self.subTest(extra), self.assertRaises(akigf.ValidationError):
                akigf.Akigf.model_validate_json(source + "," + extra + "}")
        model = akigf.Akigf.model_validate_json(source + ',"data":[1e400,1.25,9007199254740993.0]}')
        self.assertEqual(json.loads(model.model_dump_json())["data"], [10**400, 1.25, 9007199254740993])
        model = akigf.Akigf.model_validate_json(source + ',"data":[{"score":0.1234567890123456789}]}')
        self.assertEqual(model.model_dump()["data"][0]["score"], Decimal("0.1234567890123456789"))
        with self.assertRaisesRegex(ValueError, "无法原样写入"):
            model.model_dump_json()
        self.assertNotIn("data", json.loads(model.model_dump_json(exclude={"data"})))
        for token in ("0.33333333333333331", "0.10000000000000001", "66.670000000000002",
                      "-2.2250738585072014e-308", "0.3333333333333333100000000000000"):
            with self.subTest(token):
                model = akigf.Akigf.model_validate_json(source + ',"data":' + token + '}')
                self.assertIsInstance(model.data, float)
                self.assertEqual(json.loads(model.model_dump_json())["data"], float(token))
        for token in ("0.3333333333333333000000000000000000001", "6.0000000000000001", "1e-500", "9007199254740993.1"):
            with self.subTest(token):
                model = akigf.Akigf.model_validate_json(source + ',"data":' + token + '}')
                self.assertIsInstance(model.data, Decimal)
                self.assertEqual(model.data, Decimal(token))
                with self.assertRaisesRegex(ValueError, "无法原样写入"):
                    model.model_dump_json()

    def test_positions_without_rounding(self):
        event = '{"poolId":"p","charId":"c","rarity":5,"gachaTs":"1770697079082","pos":%s}'
        source = '{"uid":"1","list":[' + event + ',' + event + ']}'
        large, small = "9.007199254740993e15", "9007199254740992.0"
        doc = akigf.ArknightsAccount.model_validate_json(source % (large, small))
        self.assertEqual([e.pos for e in doc.list_], [9007199254740993, 9007199254740992])
        for pair in ((small, large), (large, "9007199254740993"), ("0e-9", "-0.0")):
            with self.subTest(pair), self.assertRaises(akigf.ValidationError):
                akigf.ArknightsAccount.model_validate_json(source % pair)


class Exchange(unittest.TestCase):
    """正文 2.1、2.2、4.5。两份档案各自合格，还须核对所选范围内的内容和次序。"""

    def check_export(self, model, expected):
        result = json.loads(model.model_dump_json())
        self.assertTrue(schema_accepts("Akigf", result))
        self.assertIsNotNone(read("Akigf", result))
        self.assertEqual(result, expected)
        return result

    def test_long_sequence_numbers(self):
        """序列号按数值比较，不受 Python 整数字符串转换的位数限制。"""
        event = {"record_type": "newtype", "kind": "draw", "poolId": "new_1", "gachaTs": "1769073164712"}
        small, large = "9" * 4301, "1" + "0" * 4301
        for numbers, valid in (((large, small), True), ((small, large), False)):
            account = {"serverId": "1", "roleId": "1", "list": [{**event, "seqId": n} for n in numbers]}
            self.assertTrue(schema_accepts("EndfieldAccount", account))
            self.assertEqual(read("EndfieldAccount", account) is not None, valid)

    def test_minor_version_round_trip(self):
        """以 v1.0 的结构核对各次版本，原有游戏的写法与未定义的字段一并保留。"""
        source = load("examples/akigf-v1.0-extension.json")
        source["newgame"] = {"records": [{"item": None, "tags": ["乙", "", "甲"]}]}
        source["arknights"][0]["list"][0]["bonusCount"] = None
        source["arknights"][0]["someapp_data"] = {"names": ["", None]}
        for version in ("v1.0", "v1.1", "v1.0"):
            with self.subTest(before=source["info"]["version"], after=version):
                model = read("Akigf", source)
                self.assertIsNotNone(model)
                model.info.version = version
                expected = {**source, "info": {**source["info"], "version": version}}
                source = self.check_export(model, expected)

    def test_arknights_partial_export(self):
        """list 可节录一次抽取。旧数据中的整次寻访只占一条记录。"""
        source = load("examples/akigf-v1.0-example.json")
        account = source["arknights"][0]
        account["someapp_data"] = {"tags": ["乙", "甲"]}
        account["list"][5]["newField"] = None
        account["legacy_list"][0]["chars"][0]["newText"] = ""
        model = read("Akigf", source)
        self.assertIsNotNone(model)
        selected = model.arknights[0]
        selected.list_ = [selected.list_[5]]
        selected.legacy_list = [selected.legacy_list[0]]
        partial = akigf.Akigf(info=model.info, arknights=[selected])
        expected = {**account, "list": [account["list"][5]], "legacy_list": [account["legacy_list"][0]]}
        self.check_export(partial, {"info": source["info"], "arknights": [expected]})

    def test_endfield_partial_export(self):
        """时间相同时，所选的两条无序列号记录内容相同，仍须一并列在有序列号的记录之后。"""
        source = load("examples/akigf-v1.0-extension.json")
        account = source["endfield"][0]
        draw = account["list"][-1]
        unnumbered = {**draw, "seqId": "unknown"}
        del unnumbered["isFree"]
        last = {**draw, "seqId": "2003"}
        account["list"] = [last, {**draw, "seqId": "2002"}, unnumbered, unnumbered, draw]
        model = read("Akigf", source)
        self.assertIsNotNone(model)
        selected = model.endfield[0]
        selected.list_ = [selected.list_[i] for i in (0, 2, 3)]
        partial = akigf.Akigf(info=model.info, endfield=[selected])
        expected = {**account, "list": [last, unnumbered, unnumbered]}
        self.check_export(partial, {"info": source["info"], "endfield": [expected]})

    def test_batch_end_partial_export(self):
        """十连后另有赠礼。按实际抽取次序选取第六抽，保留由批次末号还原的序列号。"""
        source = load("examples/akigf-v1.0-example.json")
        account = source["endfield"][0]
        draw = next(e for e in account["list"] if e["seqId"] == "871")
        gift = next(e for e in account["list"] if e["seqId"] == "872")
        draws = [{**draw, "seqId": str(n), "seq_id_source": "batch_end"} for n in range(101, 111)]
        account["list"] = [{**gift, "seqId": "111"}, *reversed(draws)]
        model = read("Akigf", source)
        self.assertIsNotNone(model)
        selected = model.endfield[0]
        in_order = [e for e in reversed(selected.list_) if e.kind == "draw"]
        selected.list_ = [in_order[5]]
        partial = akigf.Akigf(info=model.info, endfield=[selected])
        sixth = {**draw, "seqId": "106", "seq_id_source": "batch_end"}
        self.check_export(partial, {"info": source["info"], "endfield": [{**account, "list": [sixth]}]})


VALUES = [None, "", " ", "unknown", "0", "01", "7", "1769073164712", "1769073164000", "1769073164712\n", "second", 0, -1, 1, 6, 99, 1769073164,
          1769073164712, True, False, [], {}, "char", "weapon", "draw", "gift_new", "batch_end", "AKIGF", "v1.1", "v2.0", [1], {"a": {}},
          {"profile": "a", "provider": "a", "kid": "a", "value": "a"}]
FIELDS = ["seq_id_source", "gachaTs", "isFree", "rarity", "charName", "weaponName", "kind", "newField", "signature", "kid"]


def nodes(value, path=()):
    for key in (value if isinstance(value, dict) else range(len(value)) if isinstance(value, list) else ()):
        yield path + (key,)
        yield from nodes(value[key], path + (key,))


def edit(value, rng):
    """随机删除、改写或增加一个字段。"""
    path = rng.choice(list(nodes(value)))
    for key in path[:-1]:
        value = value[key]
    action = rng.random()
    if action < 0.35:
        del value[path[-1]]
    elif action < 0.85 or isinstance(value, list):
        value[path[-1]] = copy.deepcopy(rng.choice(VALUES))
    else:
        value[rng.choice(FIELDS)] = copy.deepcopy(rng.choice(VALUES))


class ModelMatchesSchema(unittest.TestCase):
    """生成的模型与 rules.py 合用时，判断必须与 JSON Schema 一致；重复和排列顺序除外，Schema 无法表达。"""

    def test_random_edits(self):
        rng = random.Random(20)
        files = [load(path) for path in sorted((ROOT / "examples").glob("*.json"))]
        accepted = 0
        for _ in range(3000):
            value = copy.deepcopy(rng.choice(files))
            for _ in range(rng.choice((1, 1, 2, 3))):
                edit(value, rng)
            try:
                model, beyond = akigf.Akigf.model_validate_json(json.dumps(value)), False
            except akigf.ValidationError as exc:
                model, beyond = None, all("重复" in error["msg"] or "从新到旧" in error["msg"] for error in exc.errors())
            self.assertEqual(schema_accepts("Akigf", value), model is not None or beyond,
                             json.dumps(value, ensure_ascii=False))
            if model is not None:
                accepted += 1
                self.assertEqual(json.loads(model.model_dump_json()), value)
        self.assertGreater(accepted, 300, "合格的样本过少，测试没有意义")

    @unittest.skipUnless(importlib.util.find_spec("datamodel_code_generator"), "未安装 datamodel-code-generator")
    def test_generated_model_is_current(self):
        result = subprocess.run([sys.executable, "-m", "datamodel_code_generator", "--check"],
                                cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
