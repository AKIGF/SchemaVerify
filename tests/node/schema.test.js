// SPDX-License-Identifier: MIT
// 以 Ajv 检查每个用例，判断应与用例一致。运行方法见 tests/README.md。
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import test from "node:test";
import Ajv2020 from "ajv/dist/2020.js";

const root = new URL("../../", import.meta.url);
const load = (path) => JSON.parse(readFileSync(new URL(path, root), "utf8"));

const ajv = new Ajv2020().addSchema(load("schema/akigf-v1.0.schema.json"), "akigf");
const checker = (name) => ajv.compile({ $ref: name === "Akigf" ? "akigf" : `akigf#/$defs/${name}` });

// 正文 4.5。结构合格后，按记录类型分别核对时间和已知的序列号。
function inOrder(list) {
  const times = new Map(), numbers = new Map();
  for (const { record_type: type, gachaTs, seqId } of list) {
    if (times.has(type) && gachaTs > times.get(type)) return false;
    times.set(type, gachaTs);
    if (seqId === "unknown") continue;
    const number = BigInt(seqId);
    if (numbers.has(type) && number >= numbers.get(type)) return false;
    numbers.set(type, number);
  }
  return true;
}

for (const { class: name, base, cases } of load("fixtures/cases-v1.json").groups) {
  const check = checker(name);
  for (const { name: title, data, set, remove = [], valid, schema_valid: expected = valid } of cases) {
    test(`${name}：${title}`, () => {
      const value = data ?? { ...base, ...set };
      for (const key of remove) delete value[key];
      const accepted = check(value);
      assert.equal(accepted, expected, JSON.stringify(check.errors));
      if (name === "EndfieldAccount" && accepted) assert.equal(inOrder(value.list), valid);
    });
  }
}

for (const file of readdirSync(new URL("examples/", root)).filter((file) => file.endsWith(".json"))) {
  test(`examples/${file}`, () => {
    const check = checker("Akigf");
    assert.ok(check(load(`examples/${file}`)), JSON.stringify(check.errors));
  });
}
