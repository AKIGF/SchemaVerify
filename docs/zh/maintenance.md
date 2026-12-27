# 维护与校验

[English](../en/maintenance.md)

以下命令均从 SchemaVerify 根目录执行。

## 同步标准文件

AKIGF 仓库维护 JSON Schema、完整示例、扩展示例、签名示例及配套公钥。SchemaVerify 保存这五个文件的副本，可独立构建和校验。

AKIGF 与 SchemaVerify 位于同一父目录下时，可直接比较本地副本。目录不同时，可在命令末尾指定 AKIGF 仓库路径。

```sh
python scripts/sync_spec.py --check
```

如需同步，省略 `--check`。同步后重新生成 Pydantic 模型并核对变更。

```sh
python -m pip install -e '.[dev]'
python scripts/sync_spec.py
datamodel-codegen
```

[生成配置](../../pyproject.toml)指定 [JSON Schema](../../schema/akigf-v1.0.schema.json) 为输入，[v1.py](../../python/akigf/v1.py) 为输出。生成器未覆盖的条件和跨记录规则见 [rules.py](../../python/akigf/rules.py)。更新示例时，签名示例和公钥应来自同一版本。

## 校验

```sh
python -m unittest discover -s tests/python
npm ci
npm test
(cd tests/go && go test ./...)
```

Python 用例核对生成结果、读写、命令行和可选验签。TypeScript 用例检查原始 JSON 文本及跨记录规则。Node.js 和 Go 另行核对 Schema 和签名示例。

[共享用例](../../fixtures/cases-v1.json)按模型分组。`class` 对应 Schema 的类型名，`Akigf` 表示整份档案。有 `data` 时直接使用该值，否则先在 `base` 上应用 `set`，再移除 `remove` 列出的字段。`valid` 表示预期的格式校验结果。仅依据 JSON Schema 得出的结果与其不同时，另列 `schema_valid`。

[整数用例](../../fixtures/integers-v1.json)以字符串保存原始 JSON 片段。将 `token` 原样放入待检查的字段，以免在校验前丢失精度。

[凭据样本](../../fixtures/credentials-v1.json)供命令行和 TypeScript 校验器共用，区分正常字段与须提醒核对的字段。样本不含真实凭据。

## 构建 TypeScript 包

`npm pack` 在本地编译并生成含类型声明的压缩包。更新应用依赖时，使用新生成的包并同步更新锁文件。软件包版本与档案的 `info.version` 分别管理。
