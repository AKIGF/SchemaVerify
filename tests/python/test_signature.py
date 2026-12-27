# SPDX-License-Identifier: MIT
"""签名和验证的测试。密钥均为临时生成，不访问网络。运行方法见 tests/README.md。"""

import copy
import http.server
import json
import os
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

from cryptography.hazmat.primitives.asymmetric import ed25519, rsa
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))
from akigf import Akigf, signature  # noqa: E402

EXAMPLE = (ROOT / "examples/akigf-v1.0-signed-example.json").read_bytes()
KEY = json.loads((ROOT / "examples/keys/akigf-example.json").read_bytes())
UNSIGNED = json.loads((ROOT / "examples/akigf-v1.0-example.json").read_bytes())


def setUpModule():
    """不访问真实的公钥目录：即使未采用指定的公钥，也只会连接本机上不存在的服务。"""
    patch = mock.patch.object(signature, "DIRECTORY", "http://127.0.0.1:9/{provider}/{kid}")
    patch.start()
    unittest.addModuleCleanup(patch.stop)


def dump(doc, **options):
    return json.dumps(doc, **options).encode("utf-8")


def with_signature(doc, **fields):
    return {**doc, "signature": {**doc.get("signature", {}), **fields}}


class SignatureCase(unittest.TestCase):
    def assertFails(self, reason, raw, key=KEY):
        with self.assertRaises(signature.SignatureError) as caught:
            signature.verify(raw, key)
        self.assertIn(reason, str(caught.exception))


class Example(SignatureCase):
    """仓库中的签名示例。"""

    def test_valid(self):
        self.assertEqual(signature.verify(EXAMPLE, KEY), json.loads(EXAMPLE))

    def test_layout(self):
        """空白、键的顺序、转义和数字的写法不影响签名。"""
        doc = json.loads(EXAMPLE)
        signature.verify(dump(doc, sort_keys=True), KEY)
        signature.verify(dump(doc, ensure_ascii=False, indent=8), KEY)
        signature.verify(EXAMPLE.replace(b"98.5", b"9.85e1"), KEY)

    def test_every_change(self):
        """改动任何一处，签名均会失效。"""
        def paths(value, path=()):
            for key in (value if isinstance(value, dict) else range(len(value)) if isinstance(value, list) else ()):
                yield (*path, key)
                yield from paths(value[key], (*path, key))

        doc, count = json.loads(EXAMPLE), 0
        for path in paths(doc):
            if path[0] == "signature":  # 此部分见以下两项测试
                continue
            for action in ("删除", "改写"):
                changed = parent = copy.deepcopy(doc)
                for key in path[:-1]:
                    parent = parent[key]
                if action == "删除":
                    del parent[path[-1]]
                else:
                    parent[path[-1]] = "已改动" if parent[path[-1]] != "已改动" else ""
                with self.subTest(action, path=path):
                    count += 1
                    self.assertFails("签名与内容不符", dump(changed))
        self.assertGreater(count, 80)
        doc["endfield"][0]["list"].reverse()
        self.assertFails("签名与内容不符", dump(doc))

    def test_coverage(self):
        """signature 中，仅 value 不在签名范围之内。"""
        doc = json.loads(EXAMPLE)
        for name in (*doc["signature"], "newField"):
            with self.subTest(name):
                same = signature.message(with_signature(doc, **{name: "已改动"})) == signature.message(doc)
                self.assertEqual(same, name == "value")
        # 他人将同一公钥登记到自己名下，也无法将文件冒充为自己所签
        self.assertFails("签名与内容不符", dump(with_signature(doc, provider="someone-else")), {**KEY, "provider": "someone-else"})
        self.assertFails("signature 字段不符", dump(with_signature(doc, newField=1)))

    def test_damaged(self):
        doc = json.loads(EXAMPLE)
        kid, value = doc["signature"]["kid"], doc["signature"]["value"]
        without_kid = {**doc, "signature": {name: value for name, value in doc["signature"].items() if name != "kid"}}
        for reason, raw in (
            ("文件的写法有误", b"{"),
            ("文件的写法有误", b"[]"),
            ("文件的写法有误", b"[" * 100_000),
            ("文件的写法有误", EXAMPLE.decode().encode("utf-16")),
            ("文件的写法有误", EXAMPLE.replace(b'"uid": "12345678"', b'"uid": "1", "uid": "12345678"')),
            ("文件的写法有误", EXAMPLE.replace(b"98.5", b"NaN")),
            ("文件的写法有误", EXAMPLE.replace(b"98.5", b"9007199254740993")),
            ("文件的写法有误", EXAMPLE.replace(b'"NORM_EXAMPLE_01"', b'"\\ud83d"')),
            ("文件的写法有误", dump({**doc, "signature": value})),
            ("文件没有签名", dump(UNSIGNED)),
            ("不支持的签名方案：AKIGF-NEW-v2", dump(with_signature(doc, profile="AKIGF-NEW-v2"))),
            ("不支持的签名方案", dump({**doc, "signature": {}})),
            ("value 写法有误", dump(without_kid)),
            ("value 写法有误", dump(with_signature(doc, value=f"{value}="))),
            ("value 写法有误", dump(with_signature(doc, value=None))),
            ("value 写法有误", dump(with_signature(doc, kid=kid[1:]))),
            ("value 写法有误", dump(with_signature(doc, kid=1))),
            ("value 写法有误", dump(with_signature(doc, provider="../akigf-example"))),
            ("value 写法有误", dump(with_signature(doc, provider=1))),
            ("公钥与文件中的提供方或指纹不符", dump(with_signature(doc, provider="someone-else"))),
        ):
            with self.subTest(reason, raw=raw[:60]):
                self.assertFails(reason, raw)


class Keys(SignatureCase):
    @classmethod
    def setUpClass(cls):
        cls.private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.doc = signature.sign(UNSIGNED, cls.private, "some-service")
        cls.key = signature.key_entry(cls.private.public_key(), "some-service")

    def test_sign(self):
        before = copy.deepcopy(UNSIGNED)
        self.assertEqual(signature.verify(dump(self.doc), self.key), self.doc)
        self.assertEqual(UNSIGNED, before, "不应改动传入的内容")
        self.assertEqual({name: value for name, value in self.doc.items() if name != "signature"}, before, "仅多出 signature")
        self.assertEqual(list(self.doc)[:2], ["info", "signature"])
        Akigf.model_validate(self.doc)
        again = signature.sign(json.loads(EXAMPLE), self.private, "some-service")  # 重新签名，替换他人的签名
        self.assertEqual(signature.verify(dump(again), self.key)["signature"]["provider"], "some-service")

    def test_refuse_to_sign(self):
        for reason, doc, provider in (
            ("提供方 ID", UNSIGNED, "SomeService"),
            ("arknights", {**UNSIGNED, "arknights": [{}]}, "some-service"),
            ("过大", {**UNSIGNED, "someservice": {"n": 2**60 + 1}}, "some-service"),
        ):
            with self.subTest(reason), self.assertRaisesRegex(ValueError, reason):
                signature.sign(doc, self.private, provider)

    def test_numeric_extensions(self):
        """签名版中的扩展数字仍按 JCS 处理，与字段类型的格式检查分开。"""
        source = {**UNSIGNED, "someapp_data": [1e23, 1.05e30, 1.25]}
        doc = signature.sign(source, self.private, "some-service")
        raw = dump(doc)
        Akigf.model_validate_json(raw)
        self.assertEqual(signature.verify(raw, self.key), doc)

    def test_small_key(self):
        """1024 位的密钥安全性不足，签名和验证均须拒绝。"""
        small = rsa.generate_private_key(public_exponent=65537, key_size=1024)
        with self.assertRaisesRegex(ValueError, "应为 2048"):
            signature.sign(UNSIGNED, small, "some-service")
        key = signature.key_entry(small.public_key(), "some-service")
        doc = with_signature(UNSIGNED, profile=signature.PROFILE, provider="some-service", kid=key["kid"])
        doc = with_signature(doc, value=signature._encode(small.sign(signature.message(doc), signature.PSS, SHA256())))
        self.assertFails("value 写法有误", dump(doc), key)
        # 另用长度合规的签名值，确认验签仍会拒绝长度不足的公钥。
        self.assertFails("公钥不是 2048", dump(with_signature(doc, value=self.doc["signature"]["value"])), key)

    def test_key_must_match(self):
        """目录返回的内容有任何一处不符，均不得通过。"""
        other = signature.key_entry(self.other.public_key(), "some-service")
        curve = ed25519.Ed25519PrivateKey.generate().public_key()
        curve = signature._encode(curve.public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo))
        for reason, key in (
            ("公钥已撤销", {**self.key, "status": "revoked"}),
            ("公钥已撤销", {k: v for k, v in {**self.key, "status": "revoked"}.items() if k != "public_key"}),
            ("提供方或指纹不符", {**self.key, "status": "paused"}),
            ("提供方或指纹不符", {**self.key, "provider": "someone-else"}),
            ("提供方或指纹不符", {**self.key, "alg": "RS256"}),
            ("提供方或指纹不符", other),
            ("提供方或指纹不符", {}),
            ("公钥与指纹不符", {**self.key, "public_key": other["public_key"]}),
            ("公钥的写法有误", {**self.key, "public_key": self.key["public_key"] + "="}),
            ("公钥的写法有误", {**self.key, "public_key": "AAAA"}),
            ("公钥的写法有误", {k: v for k, v in self.key.items() if k != "public_key"}),
            ("RSA 公钥", {**self.key, "public_key": curve}),
            ("返回的内容有误", [self.key]),
        ):
            with self.subTest(reason, key=str(key)[:80]):
                self.assertFails(reason, dump(self.doc), key)

    def test_directory(self):
        """以本机的服务器代替公钥目录：仅查询提供方 ID 和公钥指纹，不跟随重定向。"""
        requests, answers = [], {}

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                requests.append(self.path)
                status, headers, body = answers.get(self.path, answers["*"])
                self.send_response(status)
                for name, value in {**headers, "Content-Length": str(len(body))}.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}"
        for patch in (mock.patch.object(signature, "DIRECTORY", url + "/v1/providers/{provider}/keys/{kid}.json"),
                      mock.patch.dict(os.environ, {"no_proxy": "127.0.0.1"})):
            patch.start()
            self.addCleanup(patch.stop)

        path = f"/v1/providers/some-service/keys/{self.key['kid']}.json"
        answers["/elsewhere"] = (200, {}, dump(self.key))
        answers["*"] = (200, {}, dump(self.key))
        self.assertEqual(signature.verify(dump(self.doc)), self.doc)
        self.assertEqual(requests, [path])
        for reason, answer in (("公钥未登记", (404, {}, b"")), ("暂时无法访问", (503, {}, b"")),
                               ("暂时无法访问", (302, {"Location": url + "/elsewhere"}, b"")),
                               ("暂时无法访问", (200, {}, b"<html>")), ("公钥已撤销", (200, {}, b'{"status": "revoked"}'))):
            with self.subTest(reason, status=answer[0]):
                answers["*"] = answer
                self.assertFails(reason, dump(self.doc), None)
        self.assertNotIn("/elsewhere", requests)
        server.shutdown()
        server.server_close()
        self.assertFails("暂时无法访问", dump(self.doc), None)


class Canonicalize(unittest.TestCase):
    """RFC 8785 的规范写法。预期的结果来自 JavaScript。"""

    def test_numbers(self):
        for number, expected in ((0, "0"), (-0.0, "0"), (6.0, "6"), (-1, "-1"), (4.50, "4.5"), (0.000001, "0.000001"),
                                 (1e-7, "1e-7"), (1.5e-9, "1.5e-9"), (1e20, "100000000000000000000"), (1e21, "1e+21"),
                                 (123456789012345680000, "123456789012345680000"), (2**70, "1.1805916207174113e+21"),
                                 (333333333.33333329, "333333333.3333333"), (5e-324, "5e-324"),
                                 (-1.7976931348623157e308, "-1.7976931348623157e+308"), (2**53, "9007199254740992")):
            with self.subTest(expected):
                self.assertEqual(signature.canonicalize(number), expected)
        for number in (2**53 + 1, 123456789012345678901, 10**400, float("inf"), float("nan")):
            with self.subTest(number=str(number)[:20]), self.assertRaises(ValueError):
                signature.canonicalize(number)

    def test_strings(self):
        for string, expected in (("寻访 <a&b> /", '"寻访 <a&b> /"'), ('"\\\b\f\n\r\t', '"\\"\\\\\\b\\f\\n\\r\\t"'),
                                 ("\x00\x1f\x7f\u2028", '"\\u0000\\u001f\x7f\u2028"')):
            with self.subTest(expected):
                self.assertEqual(signature.canonicalize(string), expected)

    def test_objects(self):
        """键按 UTF-16 编码的顺序排列，因此表情符号排在 U+FB33 之前。"""
        value = {"\ufb33": 1, "😀": 2, "b": [True, None, {}], "a": [], "1": False, "": ""}
        self.assertEqual(signature.canonicalize(value), '{"":"","1":false,"a":[],"b":[true,null,{}],"😀":2,"\ufb33":1}')


if __name__ == "__main__":
    unittest.main()
