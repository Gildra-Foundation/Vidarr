"""Look up permanent armor passives omitted from the player spell book."""

import json
from pathlib import Path
import re
from source import query, REVISION


def cloth(sim):
    records = query(sim, [89744, 89745])
    out = {"revision": REVISION}
    for spec, key in [(63, 89744), (258, 89745)]:
        block = records[key]
        if (
            "Requires armor   : Cloth" not in block
            or "Modify Total Stat% (137)" not in block
        ):
            raise ValueError(key)
        (amount,) = re.findall(r"Scaled Value: ([\d.]+) [^\n]*Stat: Int ", block)
        out[str(spec)] = {"spell": key, "percent": float(amount)}
    return out


def emit_cloth(root, manifest, line):
    data = json.loads((root / "cloth.json").read_text())
    if data.pop("revision") != manifest["revision"]:
        raise ValueError("Mixed cloth revisions")
    for spec, key in [(63, 89744), (258, 89745)]:
        record = data[str(spec)]
        if record["spell"] != key or not 0 < record["percent"] < 100:
            raise ValueError("Unexpected cloth bonus")
        line(f'pub const CLOTH_{spec}:f64={1+record["percent"]/100};')


if __name__ == "__main__":
    import sys

    Path("data/cloth.json").write_text(json.dumps(cloth(sys.argv[1]), indent=2) + "\n")
