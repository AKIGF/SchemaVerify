# SchemaVerify 使用说明

[English](../en/README.md)

SchemaVerify 是 [AKIGF](https://akigf.org/) 的参考实现，供开发者检查寻访与申领记录。交换规则以 AKIGF 标准和对应版本的 JSON Schema 为准。

## TypeScript

使用 Node.js 20.10 或更高版本。在仓库根目录执行以下命令，生成供浏览器和 Node.js 使用的 ESM 包。

```sh
npm ci
npm pack
```

在应用项目中用 `npm install` 安装生成的 `.tgz` 文件。校验时传入原始 JSON 文本，以便识别重复的字段名并准确比较抽取位置。

整数字段按数值判定。数值为整数时，小数和指数写法均可使用。字符串和布尔值不能代替整数。

```ts
import { checkArchive, type Problem } from '@akigf/validator'

const hints: Problem[] = []
const error = checkArchive(source, hints, 'zh-CN')
```

未发现错误时返回 `undefined`，否则返回首个错误的 `path` 和 `message`。提醒写入 `hints`，不影响校验结果。第三个参数为提示语言，可选 `zh-CN`（默认）或 `en`。校验在本地完成，不验证签名。

`checkArchive` 使用随包提供的 Schema。已有 AKIGF v1 Schema 的项目可通过 `@akigf/validator/core` 传入自己的副本。下例只编译一次，所得函数可逐份校验档案。

```ts
import { createValidator } from '@akigf/validator/core'
import schema from './akigf-v1.0.schema.json' with { type: 'json' }

const checkArchive = createValidator(schema)
```

## Python

使用 Python 3.10 或更高版本。在仓库根目录安装后，可通过命令行检查一份或多份档案。

```sh
python -m pip install .
akigf-validate examples/akigf-v1.0-example.json
```

退出码 `0` 表示全部通过，`1` 表示有档案未通过，`2` 表示用法或环境有误。提醒不影响退出码。

应用可通过 `Akigf.model_validate_json` 直接读取原始 JSON。该方法检查重复的字段名、数字、字段取值和记录之间的关系。已解析的对象可用 `Akigf.model_validate` 检查。疑似凭据由命令行另行提示。

```python
from pathlib import Path
from akigf import Akigf

source = Path("examples/akigf-v1.0-example.json").read_bytes()
archive = Akigf.model_validate_json(source)
text = archive.model_dump_json(indent=2)
```

扩展字段中的小数读作 `float`。若有效数字超过 17 位且无法准确表示，则以 `Decimal` 保留原值，此时 `model_dump_json` 会报错。

重新导出签名版档案前，须移除签名（`archive.signature = None`）。

### 可选的签名验证

采用 `AKIGF-RSA-PSS-v1` 时，格式检查包括提供方 ID、公钥指纹和签名值的写法。其他方案仅检查通用字段。格式检查通过不代表签名有效。

命令行默认不验证签名。需要验签时安装 `sign` 依赖。使用示例公钥可在本地核对签名示例。

```sh
python -m pip install '.[sign]'
akigf-validate --key examples/keys/akigf-example.json examples/akigf-v1.0-signed-example.json
```

`--key` 只使用指定的公钥，不查询公钥目录及撤销状态。`--verify` 会根据提供方 ID 和公钥指纹查询 AKIGF 公钥目录，不上传档案。两个选项不能同时指定。示例公钥仅用于本地演示。

对普通版档案使用 `--key` 或 `--verify` 时，命令行会报告缺少签名，退出码为 `1`。

## 更新参考实现

JSON Schema 与示例从 AKIGF 仓库同步。维护步骤见 SchemaVerify 仓库中的 `docs/zh/maintenance.md`。
