"""Static equipment cache for the pinned MID1/MID2 profiles. Never run combat."""

import csv
import json
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from source import REVISION, LEVEL

FIELDS = "Str Agi Sta Int Spi AgiInt StrAgi StrInt StrAgiInt Health Mana Rage Energy Focus Runic MaxHealth MaxMana MaxRage MaxEnergy MaxFocus MaxRunic SP AP Exp InvExp Hit InvHit Crit Haste Mastery Vers Leech RunSpeed Avoidance Cor Rcor Armor BonusArmor Resil Dodge Parry BlockR PvPP Wdps WOHdps All".split()
SLOTS = "head neck shoulders back chest wrists hands waist legs feet finger1 finger2 trinket1 trinket2 main_hand off_hand".split()
CACHE = Path("data/stock_items.tsv")
CONTROLS = Path("tests/stock_totals.tsv")


def spec_id(cls, spec):
    specs = json.loads(Path("data/manifest.json").read_text())["specs"]
    key = (cls + spec).replace("_", "").lower()
    (ident,) = [
        int(i) for i, (_, name) in specs.items() if name.lower().replace("_", "") == key
    ]
    return ident


# Synthetic stat-only controls. Use the same class for armor and tier.
PROBES = [
    ("Paladin_Protection", "holy", "Shaman_Elemental"),
    ("Priest_Shadow", "discipline", None),
    ("Priest_Shadow", "holy", None),
    ("Shaman_Elemental", "restoration", None),
    ("Monk_Windwalker", "mistweaver", "Priest_Shadow_Archon"),
    ("Druid_Balance", "restoration", None),
    ("Evoker_Devastation", "preservation", None),
    ("Evoker_Devastation", "augmentation", None),
]


def additional(root, directory):
    paths = []
    for base, spec, weapons in PROBES:

        def lines(name):
            return (
                (Path(root) / "profiles" / "MID1" / f"MID1_{name}.simc")
                .read_text()
                .splitlines()
            )

        original = lines(base)
        cls = original[0].split("=")[0]
        gear = [
            s for s in original if s.split("=")[0] in SLOTS[:-2] + ["level", "race"]
        ]
        gear.extend(s for s in lines(weapons or base) if s.split("=")[0] in SLOTS[-2:])
        path = Path(directory) / f"Probe_{cls}_{spec}.simc"
        path.write_text("\n".join([cls + "=Stock", "spec=" + spec, *gear]) + "\n")
        paths.append(path)
    return paths


def probe(sim, path):
    lines = path.read_text().splitlines()
    cls = lines[0].split("=")[0]
    options = {}
    for line in lines:
        k, _, v = line.partition("=")
        if k in SLOTS or k in ("level", "spec", "race"):
            if k in options:
                raise ValueError(f"duplicate {k}")
            options[k] = v
    ident = spec_id(cls, options["spec"])
    if int(options["level"]) != LEVEL or not set(SLOTS[:-1]) <= options.keys():
        raise ValueError("Incomplete stock gear")
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "gear.json"
        run = subprocess.run(
            [
                sim,
                cls + "=Stock",
                *[f"{k}={v}" for k, v in options.items()],
                "iterations=1",
                "threads=1",
                "max_time=1",
                "debug=1",
                "optimal_raid=0",
                "food=disabled",
                "potion=disabled",
                "augmentation=disabled",
                "flask=disabled",
                "temporary_enchant=disabled",
                "actions.precombat=snapshot_stats",
                "actions=wait,sec=1",
                "seed=71400",
                "json2=" + str(report),
            ],
            text=True,
            capture_output=True,
            timeout=45,
        )
        if run.returncode:
            raise ValueError((run.stderr + run.stdout[-280:])[:400])
        doc = json.loads(report.read_text())
    actor = doc["sim"]["players"][0]
    if (
        doc["git_revision"] != REVISION
        or actor["level"] != LEVEL
        or actor["specialization"].replace(" ", "").lower()
        != (options["spec"] + cls).replace("_", "").lower()
        or actor["race"]
        != {"dracthyr": "dracthyr_horde"}.get(options["race"], options["race"].lower())
        or set(actor["gear"]) != set(SLOTS) & set(options)
    ):
        raise ValueError("Wrong revision, actor or slots")
    (line,) = re.findall(r"Player 'Stock' total gear stats: (.*)", run.stdout)
    stats = dict(x.split("=") for x in line.split())
    if list(stats) != FIELDS:
        raise ValueError(list(stats))
    total = [int(v) for v in stats.values()]
    rows = []
    for slot, g in actor["gear"].items():
        values = g["gildra_applied_stats_v1"]
        if (
            g["gildra_metadata_version"] != 2
            or g["unknown_bonus_count"]
            or not g["redirected_stats_known"]
            or len(values) != len(FIELDS)
            or not all(v.is_integer() for v in values)
        ):
            raise ValueError(("unresolved stats", slot, g["id"]))
        weapon = g.get("gildra_weapon", {})
        if g["item_class"] == 2 and not weapon:
            raise ValueError(("missing weapon", slot))
        rows.append(
            [
                path.stem,
                ident,
                slot,
                g["id"],
                g["ilevel"],
                g["item_class"],
                g["item_subclass"],
                g["set_id"],
                int(not g["gildra_no_item_effects"]),
                int(g["unique_equipped"]),
                int(g["content_tuning_known"]),
                *[
                    weapon.get(k, 0)
                    for k in ("minDamage", "maxDamage", "speedSeconds", "dps")
                ],
                g["encoded_item"],
                *map(int, values),
            ]
        )
    sums = [sum(col) for col in zip(*(r[-len(FIELDS) :] for r in rows), strict=True)]
    if sums != total:
        raise ValueError([(k, x, y) for k, x, y in zip(FIELDS, sums, total) if x != y])
    return rows, [path.stem, ident, *total]


def capture(sim, root):
    profiles = sorted((Path(root) / "profiles").glob("MID[12]/*.simc"))
    if [p.stem for p in profiles] != [
        r["profile"]
        for r in csv.DictReader(Path("tests/loadouts.csv").read_text().splitlines())
    ]:
        raise ValueError("Unexpected profile inventory")
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(4) as pool:
        profiles.extend(additional(root, tmp))
        jobs = [pool.submit(probe, sim, p) for p in profiles]
    rows = []
    checks = []
    for p, j in zip(profiles, jobs):
        if j.exception():
            print(p.stem, str(j.exception())[:200])
        else:
            items, control = j.result()
            rows.extend(items)
            checks.append(control)
    print(
        len(checks),
        len(set(r[1] for r in rows)),
        len(rows),
        len(set(r[3] for r in rows)),
    )
    if len(checks) != len(profiles):
        raise ValueError("Incomplete inventory")
    for path, fields, records in [
        (
            CACHE,
            "slot id level class subclass set effects unique tuning_known min max speed dps encoded".split(),
            rows,
        ),
        (CONTROLS, [], checks),
    ]:
        with path.open("w") as out:
            out.write(f"# {REVISION} {LEVEL}\n")
            writer = csv.writer(out, delimiter="\t", lineterminator="\n")
            writer.writerow(["profile", "spec", *fields, *FIELDS])
            writer.writerows(records)


if __name__ == "__main__":
    import sys

    capture(*sys.argv[1:])
