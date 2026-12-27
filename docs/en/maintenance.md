# Maintenance and validation

[简体中文](../zh/maintenance.md)

Run these commands at the root of SchemaVerify.

## Syncing the specification files

The AKIGF repository maintains the JSON Schema, the complete example, the extension example, the signed example and its public key. SchemaVerify keeps copies of these five files so it can build and run independently.

If both repositories share a parent directory, compare the local copies with the following command. Otherwise, append the path to your AKIGF checkout.

```sh
python scripts/sync_spec.py --check
```

Omit `--check` to update the copies. Regenerate the Pydantic models and review the changes after syncing.

```sh
python -m pip install -e '.[dev]'
python scripts/sync_spec.py
datamodel-codegen
```

The [generator configuration](../../pyproject.toml) specifies the [JSON Schema](../../schema/akigf-v1.0.schema.json) as input and [v1.py](../../python/akigf/v1.py) as output. [rules.py](../../python/akigf/rules.py) covers additional conditions and relationships between records. Keep the signed example and its public key from the same revision.

## Validation

```sh
python -m unittest discover -s tests/python
npm ci
npm test
(cd tests/go && go test ./...)
```

Python tests cover model generation, reading and writing files, command-line usage and optional signature verification. TypeScript tests check JSON text and relationships between records. Node.js and Go also check the schema and the signed example independently.

The [shared cases](../../fixtures/cases-v1.json) are grouped by model. The `class` field names the schema type, with `Akigf` representing a complete file. Use `data` directly when present. Otherwise, apply `set` to `base` and remove the fields listed in `remove`. The `valid` field gives the expected validation result. The optional `schema_valid` field records the result of schema validation alone when it differs.

The [integer cases](../../fixtures/integers-v1.json) store raw JSON fragments as strings. Insert each `token` verbatim as the field value to avoid rounding before validation.

The command-line and TypeScript validators share [credential samples](../../fixtures/credentials-v1.json) that distinguish ordinary fields from those that call for a reminder. The samples contain no real credentials.

## Building the TypeScript package

`npm pack` builds a local archive with type declarations. When updating an app, install the new package and update the lockfile. Package versions are independent of the file’s `info.version`.
