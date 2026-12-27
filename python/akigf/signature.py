# SPDX-License-Identifier: MIT
"""签名和验证，实现签名方案 AKIGF-RSA-PSS-v1，规则见标准正文第 6 节。须另行安装 cryptography。

    from akigf import signature

    signed = signature.sign(doc, private_key, "my-service")  # 服务端签名，得到签名版的内容
    doc = signature.verify(raw)                              # 验证，未通过时抛出 SignatureError
"""

import base64
import hashlib
import http.client
import json
import math
import urllib.error
import urllib.request
from decimal import Decimal
from typing import Any

from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat, load_der_public_key

from .rules import PROVIDER, RSA_PSS_V1
from .source import read_json
from .v1 import Akigf, Signature

PROFILE = RSA_PSS_V1
DIRECTORY = "https://akigf.org/v1/providers/{provider}/keys/{kid}.json"
KEY_SIZES = (2048, 3072, 4096)
PSS = padding.PSS(mgf=padding.MGF1(SHA256()), salt_length=32)


class SignatureError(ValueError):
    """签名未通过验证，内容为原因。"""


# ---------------------------------------------------------------- 签名


def sign(doc: dict[str, Any], private_key: rsa.RSAPrivateKey, provider: str) -> dict[str, Any]:
    """以服务端的私钥签名，返回签名版的内容，不改动 doc；原有的签名会被替换。provider 为 AKIGF 分配的提供方 ID。"""
    if private_key.key_size not in KEY_SIZES:
        raise ValueError("RSA 密钥应为 2048、3072 或 4096 位")
    if not PROVIDER.fullmatch(provider):
        raise ValueError("提供方 ID 应为 1 至 64 个小写英文字母、数字或连字符，首尾应为字母或数字")
    signature = {"profile": PROFILE, "provider": provider, "kid": fingerprint(private_key.public_key())}
    rest = {name: value for name, value in doc.items() if name not in ("info", "signature")}
    signed = {"info": doc["info"], "signature": signature, **rest}
    signature["value"] = _encode(private_key.sign(message(signed), PSS, SHA256()))
    Akigf.model_validate(signed)  # 不合格的文件不予签名
    return signed


def message(doc: dict[str, Any]) -> bytes:
    """签名的对象：整份文件去除 signature.value，转换为规范写法，并在开头加上签名方案的名称。"""
    signature = {name: value for name, value in doc["signature"].items() if name != "value"}
    return f"{PROFILE}\n{canonicalize({**doc, 'signature': signature})}".encode("utf-8")


def fingerprint(public_key: rsa.RSAPublicKey) -> str:
    """公钥指纹（kid）。"""
    return _encode(hashlib.sha256(_der(public_key)).digest())


def key_entry(public_key: rsa.RSAPublicKey, provider: str) -> dict[str, Any]:
    """公钥在目录中的写法，即查询时返回的内容。"""
    return {"provider": provider, "kid": fingerprint(public_key), "alg": "PS256", "status": "active",
            "public_key": _encode(_der(public_key))}


def _der(public_key: rsa.RSAPublicKey) -> bytes:
    return public_key.public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)


# ---------------------------------------------------------------- 验证


def verify(raw: bytes, key: dict[str, Any] | None = None) -> dict[str, Any]:
    """验证一份签名版文件，通过时返回读取的内容。检查签名对象及签名值，档案其余部分的格式另行核对。

    raw 为文件的原始内容；key 为公钥目录返回的内容，省略时联网查询，仅发送提供方 ID 和公钥指纹。
    """
    try:
        # JCS 按双精度浮点数处理小数和指数形式。验签使用原始字节，独立于模型的整数判定。
        doc = read_json(raw, parse_float=float)
        signature = doc.get("signature")
        content = None if signature is None else message(doc)
    except (AttributeError, TypeError, ValueError, RecursionError) as exc:
        raise SignatureError(f"文件的写法有误：{exc}") from None
    if content is None:
        raise SignatureError("文件没有签名")
    if signature.get("profile") != PROFILE:
        raise SignatureError(f"不支持的签名方案：{signature.get('profile')}")
    try:
        fields = Signature.model_validate(signature)
        provider, kid, value = fields.provider, fields.kid, _decode(fields.value)
        if not PROVIDER.fullmatch(provider) or len(_decode(kid)) != 32:
            raise ValueError
    except (TypeError, ValueError):
        raise SignatureError("signature 字段不符，或 provider、kid、value 写法有误") from None
    public_key = _public_key(fetch_key(provider, kid) if key is None else key, provider, kid)
    try:
        public_key.verify(value, content, PSS, SHA256())
    except InvalidSignature:
        raise SignatureError("签名与内容不符") from None
    return doc


def fetch_key(provider: str, kid: str) -> dict[str, Any]:
    """从公钥目录查询公钥。"""
    try:
        with urllib.request.build_opener(_NoRedirect).open(DIRECTORY.format(provider=provider, kid=kid), timeout=10) as response:
            return json.loads(response.read(65536))
    except urllib.error.HTTPError as exc:
        exc.close()
        raise SignatureError("公钥未登记" if exc.code == 404 else f"公钥目录暂时无法访问：HTTP {exc.code}") from None
    except (OSError, ValueError, http.client.HTTPException) as exc:
        raise SignatureError(f"公钥目录暂时无法访问：{exc}") from None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any) -> None:
        """公钥只能来自目录本身，不跟随重定向。"""


def _public_key(key: Any, provider: str, kid: str) -> rsa.RSAPublicKey:
    if not isinstance(key, dict):
        raise SignatureError("公钥目录返回的内容有误")
    if key.get("status") == "revoked":
        raise SignatureError("公钥已撤销")
    if [key.get(name) for name in ("provider", "kid", "alg", "status")] != [provider, kid, "PS256", "active"]:
        raise SignatureError("公钥与文件中的提供方或指纹不符")
    try:
        public_key = load_der_public_key(_decode(key["public_key"]))
    except (KeyError, TypeError, ValueError, UnsupportedAlgorithm):
        raise SignatureError("公钥的写法有误") from None
    if not isinstance(public_key, rsa.RSAPublicKey) or public_key.key_size not in KEY_SIZES:
        raise SignatureError("公钥不是 2048、3072 或 4096 位的 RSA 公钥")
    if fingerprint(public_key) != kid:
        raise SignatureError("公钥与指纹不符")
    return public_key


# ---------------------------------------------------------------- 编码


def canonicalize(value: Any) -> str:
    """RFC 8785（JCS）的规范写法：内容相同的 JSON，得到的文本也相同。"""
    if isinstance(value, dict):
        keys = sorted(value, key=lambda key: key.encode("utf-16-be"))
        return "{" + ",".join(f"{canonicalize(key)}:{canonicalize(value[key])}" for key in keys) + "}"
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(map(canonicalize, value)) + "]"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return _number(value)
    return json.dumps(value, ensure_ascii=False)


def _number(value: int | float) -> str:
    """数字的写法与 JavaScript 相同。"""
    try:
        number = float(value)
    except OverflowError:
        number = math.inf
    if not math.isfinite(number):
        raise ValueError(f"数字 {value} 超出双精度浮点数的范围")
    if number == 0:
        return "0"
    negative, digit_tuple, exponent = Decimal(repr(number)).as_tuple()
    digits = "".join(map(str, digit_tuple))
    point = len(digits) + exponent  # 小数点位于第几位数字之后
    digits = digits.rstrip("0")
    if len(digits) <= point <= 21:
        text = digits + "0" * (point - len(digits))
    elif 0 < point <= 21:
        text = f"{digits[:point]}.{digits[point:]}"
    elif -6 < point <= 0:
        text = "0." + "0" * -point + digits
    else:
        text = digits[0] + ("." + digits[1:] if len(digits) > 1 else "") + f"e{point - 1:+d}"
    text = "-" * negative + text
    if number != value and text != str(value):  # 整数过大，以 JavaScript 读取时数值会改变
        raise ValueError(f"整数 {value} 过大，应写作字符串")
    return text


def _encode(data: bytes) -> str:
    """不带填充的 Base64url。"""
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _decode(text: str) -> bytes:
    data = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    if _encode(data) != text:  # 标准库会忽略多余的字符
        raise ValueError("Base64url 的写法有误")
    return data
