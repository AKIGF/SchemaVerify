# SchemaVerify

[简体中文](docs/zh/README.md) · [English](docs/en/README.md) · [AKIGF](https://akigf.org/)

AKIGF v1.0 草案的参考实现，提供 TypeScript 校验器、Python 数据模型、命令行校验器与可选的签名验证。

Reference implementations for the AKIGF v1.0 draft, including a TypeScript validator, Python models, a command-line validator and optional signature verification.

## TypeScript

使用前须在本地构建并安装软件包，步骤见[使用说明](docs/zh/README.md#typescript)。

Build and install the package locally before use. See the [usage guide](docs/en/README.md#typescript) for the steps.

```ts
import { checkArchive, type Problem } from '@akigf/validator'

const hints: Problem[] = []
const error = checkArchive(source, hints, 'en')
```

`source` 为原始 JSON 文本。校验通过时返回 `undefined`，否则返回首个错误的位置与说明。提醒单独写入 `hints`。

Pass the original JSON text as `source`. The return value is `undefined` on success or the first error with its location and message. The validator appends any reminders to `hints`.

## Python

将原始 JSON 文本或 UTF-8 字节传入模型，以便检查重复字段和数字。验签为可选功能。

Pass the original JSON text or UTF-8 bytes to the model to check for duplicate keys and validate numbers. Signature verification is optional.

```python
from akigf import Akigf

archive = Akigf.model_validate_json(source)
```

```sh
python -m pip install .
akigf-validate examples/akigf-v1.0-example.json
```

[MIT](LICENSE) © 2026 AKIGF contributors
