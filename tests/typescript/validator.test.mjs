// SPDX-License-Identifier: MIT
import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'
import test from 'node:test'
import { checkArchive } from '@akigf/validator'

const examples = new URL('../../examples/', import.meta.url)
const { groups } = JSON.parse(readFileSync(new URL('../../fixtures/cases-v1.json', import.meta.url), 'utf8'))
const { info } = groups.find((group) => group.class === 'Akigf').base

test('示例档案', () => {
  for (const file of readdirSync(examples).filter((name) => name.endsWith('.json')))
    assert.equal(checkArchive(readFileSync(new URL(file, examples), 'utf8')), undefined, file)
})

test('中英文提示对应相同的字段与判断结果', () => {
  for (const source of ['{}', '{"info":', '{"a":1,"a":2}', JSON.stringify({ info, token: 'item_1' })]) {
    const zh = [], en = []
    const original = checkArchive(source, zh)
    const translated = checkArchive(source, en, 'en')
    assert.equal(Boolean(original), Boolean(translated))
    if (original?.path.startsWith('$')) assert.equal(translated.path, original.path)
    assert.deepEqual(en.map(h => h.path), zh.map(h => h.path))
    assert.doesNotMatch(JSON.stringify({ translated, en }), /\p{Script=Han}/u)
  }
})

// 复用档案、账号和明日方舟记录的共享用例。
for (const [type, wrap] of Object.entries({
  Akigf: (value) => value,
  Signature: (signature) => ({ info, signature }),
  ArknightsAccount: (account) => ({ info, arknights: [account] }),
  ArknightsEvent: (event) => ({ info, arknights: [{ uid: '1', list: [event] }] }),
  ArknightsLegacyEvent: (event) => ({ info, arknights: [{ uid: '1', list: [], legacy_list: [event] }] }),
  EndfieldAccount: (account) => ({ info, endfield: [account] }),
})) {
  const { base, cases } = groups.find((group) => group.class === type)
  test(type, () => {
    for (const { name, data, set, remove = [], valid } of cases) {
      const value = data ?? { ...base, ...set }
      for (const key of remove) delete value[key]
      assert.equal(checkArchive(JSON.stringify(wrap(value))) === undefined, valid, name)
    }
  })
}

test('旧数据的 ts 重复或顺序有误时，中英文提示均指向相应记录', () => {
  const { base: legacy } = groups.find((group) => group.class === 'ArknightsLegacyEvent')
  const path = '$.arknights[0].legacy_list[1]'
  for (const lang of ['zh-CN', 'en']) {
    const check = (next) => checkArchive(JSON.stringify({
      info, arknights: [{ uid: '1', list: [], legacy_list: [legacy, next] }],
    }), [], lang)
    assert.deepEqual(check({ ...legacy, pool: '甲' }), {
      path, message: lang === 'en' ? 'This account already has a legacy record with the same ts.' : '同一账号内的 ts 重复。',
    })
    assert.deepEqual(check({ ...legacy, ts: legacy.ts + 1 }), {
      path, message: lang === 'en' ? 'Order legacy records by descending ts.' : '旧数据应按 ts 从大到小排列。',
    })
  }
})

test('重复字段、BOM、整数写法和自定义字段', () => {
  const source = JSON.stringify({ info })
  const append = (fields) => source.slice(0, -1) + ',' + fields + '}'
  assert.ok(checkArchive('\uFEFF' + source))
  assert.equal(checkArchive(source.replace(String(info.export_timestamp), info.export_timestamp + '.0')), undefined)
  assert.ok(checkArchive(append('"a":{"key":1,"ke\\u0079":2}')))
  assert.equal(checkArchive(append('"someapp_data":[9007199254740992,9007199254740993,-9007199254740993,"9007199254740993"]')), undefined)
  assert.equal(checkArchive(append('"a":[{"pos":6.0},{"pos":6.0}],"x":"a:b"')), undefined)
})

test('按原文判断数值是否为整数，避免浮点舍入', () => {
  const cases = JSON.parse(readFileSync(new URL('../../fixtures/integers-v1.json', import.meta.url), 'utf8'))
  const source = JSON.stringify({ info, endfield: [{ serverId: '1', roleId: '1', list: [], channelMasterId: 'n' }] })
  for (const { token, integer } of cases)
    assert.equal(checkArchive(source.replace('"n"', token)) === undefined, integer, token)
})

test('大整数不影响格式判断，比较 pos 时保留原值', () => {
  const record = { gachaTs: '1770697079082', charId: 'c', poolId: 'p', rarity: 5 }
  const check = (first, second) => {
    const data = { info, arknights: [{ uid: '1', list: [{ ...record, pos: 'a' }, { ...record, pos: 'b' }] }] }
    return checkArchive(JSON.stringify(data).replace('"a"', first).replace('"b"', second))
  }
  const x = '9007199254740993'
  const y = '9007199254740992'
  assert.equal(check(x, y), undefined)
  assert.equal(check(x + '.0', y + 'e0'), undefined)
  assert.equal(check('90071992547409930e-1', '9.007199254740992e15'), undefined)
  assert.equal(check('1e400', '9e399'), undefined)
  assert.equal(check('1.01e400', '1e400'), undefined)
  assert.equal(check('1e999999999', '1e400'), undefined)
  assert.match(check('1e400', '10e399').message, /重复/)
  assert.match(check('1e400', '1.001e400').message, /从大到小/)
  assert.match(check('1e400', '-1e400').message, /不能小于/)
  assert.match(check(x, x + '.00').message, /重复/)
  assert.match(check('0e-300', '-0.0').message, /重复/)
  assert.match(check('9.007199254740992e15', x + '.0').message, /从大到小/)
  assert.equal(check(y, '9007199254740991'), undefined)
  assert.match(check(x, x).message, /重复/)
  assert.match(check(y, x).message, /从大到小/)
  assert.match(check('"' + x + '"', y).message, /整数/)
})

test('大数不得越过时间戳上限，非 JSON 数字仍报错', () => {
  const source = JSON.stringify({ info })
  for (const token of ['1e400', '-1e400', 'NaN', 'Infinity', '-Infinity', '1e-500'])
    assert.ok(checkArchive(source.replace(String(info.export_timestamp), token)), token)
})

test('疑似凭据只作提醒，不影响校验结果', () => {
  const cases = JSON.parse(readFileSync(new URL('../../fixtures/credentials-v1.json', import.meta.url), 'utf8'))
  for (const { field, value, result } of cases) {
    const source = JSON.stringify({ info, someapp_data: [{ [field]: value }] })
    for (const text of [source, source.replaceAll('&', '\\u0026')]) {
      const hints = []
      assert.equal(checkArchive(text, hints), undefined, field)
      assert.deepEqual(hints.map(h => h.path), result === 'hint' ? ['$.someapp_data[0].' + field] : [], field)
      assert.doesNotMatch(JSON.stringify(hints), /SECRET/)
    }
  }
})

test('提醒不掩盖格式错误，格式有误时仍列全提醒', () => {
  const source = JSON.stringify({ info, token: 'item_1', data: ['', 'https://example.com/?token=SECRET'] })
  for (const [text, message] of [
    [source],
    [source.slice(0, -1) + ',"endfield":{}}', /数组/],
    ['{"a":{"b":1,"b":2},' + source.slice(1), /重复/],
    [source.replace(String(info.export_timestamp), '$&.1'), /整数/],
  ]) {
    const hints = []
    const problem = checkArchive(text, hints)
    if (message) assert.match(problem.message, message)
    else assert.equal(problem, undefined)
    assert.deepEqual(hints.map(h => h.path), ['$.token', '$.data[1]'])
  }
})

test('含疑似凭据的键名只提示行列，带点号的键名与嵌套字段可区分', () => {
  const name = 'https://example.invalid/?token=SECRET'
  for (const lang of ['zh-CN', 'en']) {
    for (const value of [true, { token: 'SECRET' }, 'Bearer SECRET']) {
      const hints = []
      const source = JSON.stringify({ info, data: { [name]: value } })
      assert.equal(checkArchive(source, hints, lang), undefined)
      assert.equal(hints.length, typeof value === 'object' ? 2 : 1)
      assert.doesNotMatch(JSON.stringify(hints), /SECRET|example\.invalid/)
      assert.match(hints[0].path, lang === 'en' ? /^Line / : /^第 /)
    }
  }
  const hints = []
  checkArchive(JSON.stringify({ info, 'app.data': { token: 'a' }, app: { data: { token: 'b' } } }), hints)
  assert.deepEqual(hints.map(h => h.path), ['$["app.data"].token', '$.app.data.token'])
})

test('签名格式提示指向相应字段，仅限本版方案', () => {
  const { signature } = JSON.parse(readFileSync(new URL('akigf-v1.0-signed-example.json', examples), 'utf8'))
  for (const [field, value] of Object.entries({ provider: 'Invalid Provider', kid: 'sample', value: '!' })) {
    const invalid = { ...signature, [field]: value }
    for (const lang of ['zh-CN', 'en']) {
      const problem = checkArchive(JSON.stringify({ info, signature: invalid }), [], lang)
      assert.equal(problem.path, '$.signature.' + field)
      assert.match(problem.message, field === 'provider' ? /提供方|provider/ : /Base64url/)
      assert.equal(checkArchive(JSON.stringify({ info, signature: { ...invalid, profile: 'future', extra: 1 } })), undefined)
    }
  }
})

test('武器与赠礼只显示对应类型的问题', () => {
  const base = { record_type: 'weapon', gachaTs: '1769565182199', poolId: 'weponbox_1_0_1', seqId: '61' }
  const check = (event) => checkArchive(JSON.stringify({
    info, endfield: [{ roleId: '1', serverId: '1', list: [{ ...base, ...event }] }],
  }))
  const missing = check({ kind: 'draw', rarity: 4 })
  assert.match(missing.message, /weaponId.*weaponName/)
  assert.doesNotMatch(missing.message, /charId/)
  assert.equal(check({ kind: 'gift_weapon_box' }), undefined)
  assert.equal(check({ kind: 'gift_weapon_box', rarity: 0 }).path, '$.endfield[0].list[0].rarity')
})

test('使用指定的 Schema 时，各实例互不影响', async () => {
  const { createValidator } = await import('@akigf/validator/core')
  const schema = JSON.parse(readFileSync(new URL('../../schema/akigf-v1.0.schema.json', import.meta.url), 'utf8'))
  const check = createValidator(schema)
  const alternate = createValidator({ ...schema, required: [...schema.required, 'marker'] })
  const source = JSON.stringify({ info })
  assert.equal(check(source), undefined)
  assert.match(alternate(source).message, /marker/)
  assert.equal(alternate(JSON.stringify({ info, marker: true })), undefined)
  assert.equal(checkArchive(source), undefined)
})

test('Schema 带有 $id 时仍返回终末地各类记录的错误位置', async () => {
  const { createValidator } = await import('@akigf/validator/core')
  const schema = JSON.parse(readFileSync(new URL('../../schema/akigf-v1.0.schema.json', import.meta.url), 'utf8'))
  const examples = ['https://example.org/schema/akigf-v1.0.schema.json', 'urn:example:akigf', 'https://example.org/schema#']
  for (const $id of examples) {
    const check = createValidator({ ...schema, $id })
    for (const record_type of ['char', 'weapon', 'newtype']) {
      const event = { record_type, gachaTs: '1769565182199', poolId: 'p', seqId: '1', kind: 'draw', charId: 'c', weaponId: 'w' }
      const source = (rarity) => JSON.stringify({ info, endfield: [{ roleId: '1', serverId: '1', list: [{ ...event, rarity }] }] })
      assert.equal(check(source(6)), undefined)
      assert.equal(check(source(0)).path, '$.endfield[0].list[0].rarity')
    }
  }
})
