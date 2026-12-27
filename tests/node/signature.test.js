// SPDX-License-Identifier: MIT
// 以 Node.js 内置的 crypto 验证签名示例，结论应与 Python 参考实现一致。
import assert from "node:assert/strict";
import { constants, createHash, createPublicKey, verify } from "node:crypto";
import { readFileSync } from "node:fs";
import test from "node:test";

const load = (path) => JSON.parse(readFileSync(new URL(`../../examples/${path}`, import.meta.url), "utf8"));
const entry = load("keys/akigf-example.json");
const der = Buffer.from(entry.public_key, "base64url");
const key = createPublicKey({ key: der, format: "der", type: "spki" });

// RFC 8785：键按 UTF-16 编码排序，字符串和数字采用 JSON.stringify 的写法
function canonicalize(value) {
  if (Array.isArray(value)) return `[${value.map(canonicalize).join(",")}]`;
  if (value === null || typeof value !== "object") return JSON.stringify(value);
  return `{${Object.keys(value).sort().map((name) => `${JSON.stringify(name)}:${canonicalize(value[name])}`).join(",")}}`;
}

function verified(doc) {
  const { value, ...signature } = doc.signature;
  const message = Buffer.from(`AKIGF-RSA-PSS-v1\n${canonicalize({ ...doc, signature })}`);
  const options = { key, padding: constants.RSA_PKCS1_PSS_PADDING, saltLength: 32 };
  return verify("sha256", message, options, Buffer.from(value, "base64url"));
}

test("签名示例通过验证，改动之后则不通过", () => {
  const doc = load("akigf-v1.0-signed-example.json");
  assert.equal(createHash("sha256").update(der).digest("base64url"), entry.kid);
  const { profile, provider, kid } = doc.signature;
  assert.deepEqual([profile, provider, kid], ["AKIGF-RSA-PSS-v1", entry.provider, entry.kid]);
  assert.ok(verified(doc));
  doc.arknights[0].list[0].rarity = 4;
  assert.ok(!verified(doc));
});
