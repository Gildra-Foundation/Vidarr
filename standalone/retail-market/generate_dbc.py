"""Rebuild the four numeric Retail tables from a local static DBC export."""

import argparse
import gzip
import hashlib
import io
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from retail_search import fury_allocations, market_allocations, market_gear, market_levels


EXPORTS = {
    "m54/levels3.db": market_levels.tables,
    "m54/weapons.db": market_levels.weapons,
    "m55/stats.db": market_allocations.tables,
    "m56/gear.db": market_gear.tables,
}


def generate(source):
    if EXPORTS.keys() != fury_allocations.TABLES.keys():
        raise ValueError("unexpected set of static tables")
    for key, export in EXPORTS.items():
        text = io.StringIO()
        export(source, text)
        raw = text.getvalue().encode("ascii")
        digest = hashlib.sha256(raw).hexdigest()
        if digest != fury_allocations.TABLES[key]:
            raise ValueError(f"{key} mismatch, check build and market-tuning.patch")
        compressed = io.BytesIO()
        with gzip.GzipFile(
            filename="", mode="wb", fileobj=compressed, mtime=0, compresslevel=9
        ) as out:
            out.write(raw)
        data = compressed.getvalue()
        name = Path(key).name + ".gz"
        print(name, len(raw), len(data), digest, hashlib.sha256(data).hexdigest())
        yield name, data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="directory containing engine/dbc/generated")
    parser.add_argument("--output", type=Path, default=HERE / "data")
    parser.add_argument("--check", action="store_true", help="compare without writing")
    args = parser.parse_args()
    # Validate all four digests before touching any existing files.
    tables = dict(generate(args.source))
    if not args.check:
        args.output.mkdir(parents=True, exist_ok=True)
    for name, data in tables.items():
        path = args.output / name
        if args.check:
            if path.read_bytes() != data:
                raise ValueError(f"{path} differs from the generated archive")
        else:
            path.write_bytes(data)


if __name__ == "__main__":
    main()
