# SPDX-License-Identifier: MIT
"""Copy the public AKIGF v1 schema and examples from a local checkout."""

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = (
    "schema/akigf-v1.0.schema.json",
    "examples/akigf-v1.0-example.json",
    "examples/akigf-v1.0-extension.json",
    "examples/akigf-v1.0-signed-example.json",
    "examples/keys/akigf-example.json",
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, nargs="?", default=ROOT.parent / "AKIGF",
                        help="AKIGF checkout (default: ../AKIGF)")
    parser.add_argument("--check", action="store_true", help="Report differences without writing")
    args = parser.parse_args()
    # Read the complete set first. In particular, keep the signed example and its public key together.
    try:
        inputs = {name: (args.source / name).read_bytes() for name in FILES}
        for data in inputs.values():
            json.loads(data)
    except (OSError, ValueError) as error:
        parser.error(str(error))

    changed = False
    for name, data in inputs.items():
        dest = ROOT / name
        if dest.is_file() and dest.read_bytes() == data:
            continue
        changed = True
        print(name)
        if not args.check:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
    return int(changed and args.check)


if __name__ == "__main__":
    raise SystemExit(main())
