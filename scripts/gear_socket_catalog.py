"""Generate level-90 socket stat deltas without retaining any DPS measurements."""

import json
import re
import sys
from pathlib import Path
from gear_socket_effects import measure, GEMS

ROOT = Path(__file__).resolve().parents[1]
TABLE = ROOT / "standalone/retail-formulas/data/sockets.jsonl"


def catalog(source, binary):
    dbc = source / "engine/dbc/generated"
    actor = (source / "profiles/MID2/MID2_Warrior_Fury.simc").read_text()
    keys = [*range(240855, 240919), *GEMS[1:]]
    items = {}
    for line in (dbc / "item_data.inc").open():
        row = re.match(r'^  \{ ".+?",\s+(\d+),.*\{ [^}]* \},\s*(\d+),', line)
        if row and int(row[1]) in keys:
            items[int(row[1])] = int(row[2])
    props = {}
    for line in (dbc / "gem_data.inc").open():
        row = re.match(r"^  \{\s*(\d+),\s*(\d+),\s*0x0000000e,\s*(\d+) \}", line)
        if row:
            props[int(row[1])] = (int(row[2]), int(row[3]))
    enchants = {}
    for line in (dbc / "spell_item_enchantment.inc").open():
        row = re.match(
            r"^  \{\s*([^{}]+),\s*\{([^}]+)\},\s*\{([^}]+)\},\s*\{([^}]+)\}", line
        )
        if not row:
            continue
        eid, sku, _, _, cap, low, high, skill, rank = map(int, row[1].split(","))
        if sku not in keys:
            continue
        if (cap, low, high, skill, rank) != (80, 80, 0, 0, 0):
            raise ValueError(sku)
        effects = [
            (int(t), int(v))
            for t, v in zip(row[2].split(","), row[4].split(","), strict=True)
            if int(t)
        ]
        if any(t not in (3, 4, 5) for t, v in effects):
            raise ValueError(sku)
        enchants[eid] = (sku, [v for t, v in effects if t == 3])
    baseline = measure(binary, actor, 0, 8)["stats"]
    for sku in keys:
        eid, description = props[items[sku]]
        match, spells = enchants[eid]
        if match != sku or len(spells) > 1:
            raise ValueError(sku)
        stats = measure(binary, actor, sku, 8)["stats"]
        diff = {
            k: stats.get(k, 0) - baseline.get(k, 0)
            for k in stats.keys() | baseline.keys()
        }
        if any(
            v and (k not in (0, 27, 28, 29, 30, 37) or v < 0 or v != int(v))
            for k, v in diff.items()
        ):
            raise ValueError(diff)
        yield dict(
            id=sku,
            description=description,
            primary=int(diff.get(0, 0)),
            armor=int(diff.get(37, 0)),
            ratings=[int(diff.get(k, 0)) for k in range(27, 31)],
            driver=next(iter(spells), 0),
        )


if __name__ == "__main__":
    data = "".join(
        json.dumps(row, separators=(",", ":")) + "\n"
        for row in catalog(Path(sys.argv[1]), Path(sys.argv[2]).resolve())
    )
    TABLE.write_text(data)
