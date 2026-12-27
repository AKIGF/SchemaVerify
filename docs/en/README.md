# Using SchemaVerify

[简体中文](../zh/README.md)

SchemaVerify provides reference implementations for checking [AKIGF](https://akigf.org/) headhunting and Arsenal Issue records. The AKIGF specification and the JSON Schema for the relevant version define the exchange format.

## TypeScript

Use Node.js 20.10 or later. Run the following commands at the repository root to build an ESM package for browsers and Node.js.

```sh
npm ci
npm pack
```

In your app, use `npm install` with the path to the resulting `.tgz` file. Pass the original JSON text so the validator can detect duplicate keys and compare draw positions accurately.

Integer fields accept numbers with an integer value, including decimal and exponential notation. Strings and booleans are not integers.

```ts
import { checkArchive, type Problem } from '@akigf/validator'

const hints: Problem[] = []
const error = checkArchive(source, hints, 'en')
```

The function returns `undefined` on success or the `path` and `message` of the first error. Reminders go into `hints` and do not affect the result. The third argument selects the message language, either `zh-CN` (default) or `en`. Validation runs locally and does not verify signatures.

`checkArchive` uses the bundled schema. Projects that already maintain a copy of the AKIGF v1 schema can supply it through `@akigf/validator/core`. The following example compiles the schema once so you can reuse the function across files.

```ts
import { createValidator } from '@akigf/validator/core'
import schema from './akigf-v1.0.schema.json' with { type: 'json' }

const checkArchive = createValidator(schema)
```

## Python

Use Python 3.10 or later. Install the package at the repository root to check one or more files from the command line.

```sh
python -m pip install .
akigf-validate examples/akigf-v1.0-example.json
```

Exit code `0` means all files passed, `1` means at least one file failed, and `2` indicates a usage or environment error. Reminders do not affect the exit code.

Use `Akigf.model_validate_json` to read the original JSON. It checks for duplicate keys and validates numbers, field values and relationships between records. For an already parsed object, use `Akigf.model_validate`. The command-line tool also flags possible credentials.

```python
from pathlib import Path
from akigf import Akigf

source = Path("examples/akigf-v1.0-example.json").read_bytes()
archive = Akigf.model_validate_json(source)
text = archive.model_dump_json(indent=2)
```

Decimals in extension fields are read as `float`. A decimal with more than 17 significant digits that a `float` cannot represent accurately is kept as `Decimal`, and `model_dump_json` raises an error.

Before re-exporting a signed file, remove its signature with `archive.signature = None`.

### Optional signature verification

For `AKIGF-RSA-PSS-v1`, format validation covers the provider ID, public key fingerprint and signature value. For other schemes, only the common fields are checked. Passing format validation does not establish that the signature is valid.

The command-line tool skips signature verification by default. Install the `sign` extra to verify signatures. The sample public key lets you verify the signed example locally.

```sh
python -m pip install '.[sign]'
akigf-validate --key examples/keys/akigf-example.json examples/akigf-v1.0-signed-example.json
```

`--key` uses the specified key without checking the public key directory or revocation status. `--verify` queries the AKIGF directory using the provider ID and key fingerprint. The file stays on your device. The two options cannot be used together. The example key is for local demonstration only.

For an unsigned file, `--key` and `--verify` report a missing signature, and the exit code is `1`.

## Updating the reference implementations

The JSON Schema and examples come from the AKIGF repository. See `docs/en/maintenance.md` in the SchemaVerify repository for maintenance instructions.
