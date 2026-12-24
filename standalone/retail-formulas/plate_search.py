"""Pandaren Slayer plate controls with optional real glove and wrist effects."""

import argparse
from functools import cached_property
from dataclasses import dataclass
from itertools import product
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from plate_reference import PLATE, options
from rage_reference import profile_args
from source import REVISION

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from retail_search.search import search
from retail_search.audit import audit
from retail_search.quality import measure, slot_gains

PROFILE = Path("../fury-poc/inputs/MID1.simc")
CACHE = Path("tests/plate_gear.json")
OUTPUT = Path("plate_search.json")
SLOTS = ("back", "neck", "finger1")
BACK = (260312, 249370, 249974, 249335, 193712, 258575, 251161, 250010)
NECK = (250247, 251096, 249337)
RING = (249369, 193708, 49812, 249336)
ROWS = list(product((0, 1), BACK, NECK, RING))
SEED = 7756000
N = 800
SECONDS = 120
RUNS = {"hybrid": (11500000, (500, 2000, 10000)), "full": (11600000, (10000,))}


@dataclass(frozen=True)
class Grid:
    cache_path: Path
    output: Path
    slots: tuple
    choices: tuple
    seconds: int
    seed: int
    offset: int
    effects: bool = False

    @cached_property
    def rows(self):
        return list(product((0, 1), *self.choices))

    @property
    def runs(self):
        return {k: (seed + self.offset, budgets) for k, (seed, budgets) in RUNS.items()}


CONTROL = Grid(CACHE, OUTPUT, SLOTS, (BACK, NECK, RING), SECONDS, SEED, 0)
EQUIPPED = Grid(
    Path("tests/effect_gear.json"),
    Path("effect_search.json"),
    ("wrists", "hands", *SLOTS),
    (
        (237834, 249326, 249948),
        (151332, 249307, 249953),
        (258575, 249370, 249335),
        (250247, 249337),
        (193708, 49812),
    ),
    90,
    7757000,
    300000,
    True,
)


def sample(sim, i, n, seed, grid=CONTROL):
    main, *items = grid.rows[i]
    args = options(4, main, False)
    real = {}
    if grid.effects:
        args = [s for s in args if not s.startswith(("wrists=", "hands="))]
        args.append("finger2=,id=249336,ilevel=289")
        for line in PROFILE.read_text().splitlines():
            if line.startswith(("wrists=", "hands=")):
                real[int(line.split(",id=")[1].split(",")[0])] = line
        if set(real) != {237834, 151332}:
            raise ValueError("Profile effects changed")
    for slot, key in zip(grid.slots, items, strict=True):
        args.append(real.get(key, f"{slot}=,id={key},ilevel=289"))
    profile = [s for s in profile_args(True, args) if not s.startswith("gear_")]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "fight.json"
        subprocess.run(
            [
                sim,
                *profile,
                *args,
                "debug=0",
                f"max_time={grid.seconds if n else 1}",
                f"iterations={max(2,n+1)}",
                f"seed={seed}",
                f"json2={path}",
            ],
            stdout=subprocess.DEVNULL,
            check=True,
        )
        doc = json.loads(path.read_text())
    (p,) = doc["sim"]["players"]
    if (
        doc["git_revision"] != REVISION
        or doc["sim"]["options"]["seed"] != seed
        or "talents=" + p["talents"] not in args
        or p["race"] != "pandaren"
    ):
        raise ValueError("Unexpected SimC profile")
    gear = p["gear"]
    for slot, key in zip(grid.slots, items, strict=True):
        if (gear[slot]["id"], gear[slot]["ilevel"]) != (
            key,
            285 if key == 237834 else 289,
        ):
            raise ValueError(slot)
    if grid.effects and (gear["finger2"]["id"], gear["finger2"]["ilevel"]) != (
        249336,
        289,
    ):
        raise ValueError("Unexpected second ring")
    if (
        any(gear[k]["item_subclass"] != 4 for k in PLATE)
        or sum(g["set_id"] == 1990 for g in gear.values()) < 4
        or any(
            g["unknown_bonus_count"]
            or g["gildra_no_item_effects"] == (g["id"] in real)
            or g["gildra_metadata_version"] != 2
            for g in gear.values()
        )
    ):
        raise ValueError("Unexpected bonuses or item effects")
    if not n:
        return gear
    if grid.effects:
        from rage_reference import sources

        if ("arcanoweave_insight" in {b["name"] for b in p["buffs"]}) != (
            237834 in items
        ) or ("voidclaw" in {a["name"] for a in sources(p["stats"])}) != (
            151332 in items
        ):
            raise ValueError("Effect mismatch")
    d = p["collected_data"]["dps"]
    if d["count"] != n:
        raise ValueError("Trial count")
    return dict(n=n, seed=seed, dps=d["mean"], se=d["mean_std_dev"])


def metadata(g):
    v = g["gildra_applied_stats_v1"]
    if len(v) != 46:
        raise ValueError("Unexpected item layout")
    result = dict(id=g["id"], strength=v[0], ratings=v[27:31], armor=v[36] + v[37])
    if w := g.get("gildra_weapon"):
        result.update(
            weapon=[
                v[0],
                w["dps"],
                round(w["speedSeconds"] * 1000),
                (w["minDamage"] + w["maxDamage"]) / 2,
            ]
        )
    return result


def cache(sim, grid=CONTROL):
    items = {}
    rows = grid.rows
    for j in range(max(map(len, grid.choices))):
        row = (0, *(choices[j % len(choices)] for choices in grid.choices))
        gear = sample(sim, rows.index(row), 0, 12345, grid)
        for slot, g in gear.items():
            label = str(g["id"]) if slot in grid.slots else slot
            entry = metadata(g)
            if not g["gildra_no_item_effects"]:
                entry.update(effect_level=g["ilevel"])
            if items.setdefault(label, entry) != entry:
                raise ValueError(label)
    if not grid.effects:
        # Stat clones retain their source IDs only for set membership.
        for line in PROFILE.read_text().splitlines():
            slot = line.partition("=")[0]
            if slot in ("wrists", "hands"):
                items[slot]["id"] = int(line.split(",id=")[1].split(",")[0])
    grid.cache_path.write_text(
        json.dumps(dict(revision=REVISION, items=items), indent=2, allow_nan=False)
        + "\n"
    )


def encode(items, i, grid=CONTROL):
    main, *keys = grid.rows[i]
    gear = {
        **items,
        **{slot: items[str(key)] for slot, key in zip(grid.slots, keys, strict=True)},
    }
    if any(gear[k]["id"] != key for k, key in zip(grid.slots, keys, strict=True)):
        raise ValueError("Cache identity mismatch")
    armor = [gear[k] for k in (*PLATE, *SLOTS)]
    effects = []
    if grid.effects:
        armor.append(gear["finger2"])
        effects = [gear[k].get("effect_level", 0) for k in ("wrists", "hands")]
        if effects != [
            285 if keys[0] == 237834 else 0,
            289 if keys[1] == 151332 else 0,
        ]:
            raise ValueError("Unrecognized gear effects")
    return encode_gear(gear, main, armor, effects)


def encode_gear(items, main, armor, effects):
    """Common batch input. Armor includes the non-weapon slots selected by the importer."""
    hands = [items["main_hand"], items["off_hand"]]
    if main:
        hands.reverse()
    ratings = [sum(a) for a in zip(*(g["ratings"] for g in armor + hands), strict=True)]
    return (
        " ".join(
            map(
                str,
                [
                    *ratings,
                    *hands[0]["weapon"],
                    *hands[1]["weapon"],
                    sum(g["strength"] for g in armor),
                    sum(g["armor"] for g in armor),
                    *(items[k]["id"] for k in PLATE),
                    *effects,
                ],
            )
        )
        + "\n"
    )


def predict(keys, grid=CONTROL, *, trials=N, seed=None):
    if seed is None:
        seed = grid.seed
    pack = json.loads(grid.cache_path.read_text())
    if pack["revision"] != REVISION:
        raise ValueError("Mixed versions")
    lines = subprocess.check_output(
        [
            "target/release/examples/rage_search",
            "4",
            str(trials),
            str(seed),
            "--native",
            str(grid.seconds),
            "--plate-effects" if grid.effects else "--plate-stats",
            str(PROFILE),
        ],
        input="".join(encode(pack["items"], i, grid) for i in keys),
        text=True,
    )
    return [
        dict(dps=float(dps), se=float(se), n=int(n), seed=seed)
        for dps, se, n in map(str.split, lines.splitlines())
    ]


def run(sim, grid=CONTROL):
    data = dict(rows=grid.rows, seconds=grid.seconds)
    for name, (seed, budgets) in grid.runs.items():
        hybrid = name == "hybrid"
        data[name] = search(
            range(len(grid.rows)),
            (lambda keys: predict(keys, grid)) if hybrid else None,
            lambda i, n, s: sample(sim, i, n, s, grid),
            seed=seed,
            budgets=budgets,
            reference_n=3000,
            workers=4,
            split=hybrid,
        )
        r = data[name]
        print(
            name,
            r["screen_seconds"],
            r["total_seconds"],
            r["final"]["shortlist"],
            r["final"]["remaining"],
            flush=True,
        )
    grid.output.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")


def report(grid=CONTROL):
    data = json.loads(grid.output.read_text())
    if list(map(tuple, data["rows"])) != grid.rows or data["seconds"] != grid.seconds:
        raise ValueError("Grid")
    for name, (seed, budgets) in grid.runs.items():
        r = data[name]
        hybrid = name == "hybrid"
        scores = {int(k): v for k, v in r["scores"].items()}
        if list(scores) != list(range(len(grid.rows))) or any(
            (row["n"], row["seed"]) != ((N, grid.seed) if hybrid else (3000, seed + i))
            for i, row in scores.items()
        ):
            raise ValueError("Samples")
        if (
            sorted(scores, key=lambda i: -scores[i]["dps"])[:5]
            != r["final"]["shortlist"]
        ):
            raise ValueError("Shortlist")
        if hybrid and list(scores.values()) != predict(scores, grid):
            raise ValueError("Replay")
        audit(r["final"], budgets, seed + len(grid.rows), split=hybrid)
        r["scores"] = scores
    print(measure(data["hybrid"], data["full"], 0))
    for axis, slot in enumerate(("weapon_order", *grid.slots)):
        print(
            slot,
            *slot_gains(data["hybrid"], data["full"], dict(enumerate(grid.rows)), axis),
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--cache")
    group.add_argument("--simc")
    parser.add_argument("--effects", action="store_true")
    args = parser.parse_args()
    grid = EQUIPPED if args.effects else CONTROL
    if args.cache:
        cache(args.cache, grid)
    elif args.simc:
        run(args.simc, grid)
    else:
        report(grid)
