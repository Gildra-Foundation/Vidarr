"""M73. Independently re-run the M68 Bloodlust controls and isolate passive raid effects."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from hashlib import sha256
import json
from math import isclose
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from .fury_build import Native
from .fury_confirm import settings
from .fury_lust_reference import N, SEED, cases, options, uptime
from .fury_raid import CONSUMABLES
from .market_effects import digest

PASSIVE = (
    "battle_shout",
    "mark_of_the_wild",
    "mystic_touch",
    "hunters_mark",
    "chaos_brand",
)
DEFAULT = (
    "harandar_celebration",
    "flask_of_the_magisters_2",
    "lights_potential_2",
    "void_touched",
)
OILS = "main_hand:thalassian_phoenix_oil_2/off_hand:thalassian_phoenix_oil_2"


def scenarios(args, base):
    lust = options(args, 1)
    yield "lust", lust
    if base:
        for name in PASSIVE:
            yield name, [*lust, f"override.{name}=1"]
    yield "combined", [*lust, *(f"override.{name}=1" for name in PASSIVE)]
    yield "raid", [*args, *(f"{name}=disabled" for name in CONSUMABLES)]
    yield "native", args


def sample(binary, signature, folder, args, swap, cache):
    # Keep raw JSON locally, including target debuffs omitted by actor-only readers.
    cmd = [
        binary,
        folder / args[0],
        *([swap] if swap else []),
        *(f"iterations={N+1}" if a.startswith("iterations=") else a for a in args[1:]),
        f"seed={SEED}",
    ]
    token = sha256(json.dumps([signature, list(map(str, cmd))]).encode()).hexdigest()
    dest = cache / f"{token}.json"
    if not dest.exists():
        with TemporaryDirectory(dir=cache) as tmp:
            subprocess.run(cmd, check=True, capture_output=True, timeout=180, cwd=tmp)
            (Path(tmp) / "report.json").replace(dest)
    return json.loads(dest.read_bytes())


def jobs(root, output, workers):
    binary = Native.ENCHANTS.executable(root)
    build = Native.ENCHANTS.verify(binary)
    actors, spec, args = settings(root)
    folder = actors / spec
    inputs = ["character.json", "specializations.json", "equipment.json"]
    profile = (folder / "armory.simc").read_text().strip()
    if (
        profile
        != f"local_json={folder/inputs[0]},spec={folder/inputs[1]},equipment={folder/inputs[2]}"
    ):
        raise ValueError("unexpected control profile")
    signature = [build, *(digest(folder / name) for name in inputs)]
    cache = output.parent / "passive-reports"
    cache.mkdir(parents=True, exist_ok=True)

    def one(entry):
        info, mode, opts = entry
        report = sample(binary, signature, folder, opts, info["cmd"], cache)
        return info, mode, opts, report

    runs = (
        (info, mode, opts)
        for info in cases(root)
        for mode, opts in scenarios(args, info["case"] == "base")
    )
    with ThreadPoolExecutor(max_workers=min(4, workers)) as pool:
        yield from pool.map(one, runs)


def passive_uptimes(mode, actor, target):
    raid = mode in ("raid", "native")
    if raid or mode == "combined":
        required = set(PASSIVE)
    elif mode == "lust":
        required = set()
    elif mode in PASSIVE:
        required = {mode}
    else:
        raise ValueError(f"unknown control {mode}")
    if raid:
        required.add("skyfury")
    source = {
        "battle_shout": (actor, 6673, 0.05),
        "mark_of_the_wild": (actor, 1126, 0.03),
        "mystic_touch": (target, 113746, 0.05),
        "hunters_mark": (target, 259556, 0.03),
        "chaos_brand": (target, 1490, 0.03),
        "skyfury": (actor, 462854, 2.0),
    }
    durations = {}
    for name, (unit, spell, magnitude) in source.items():
        matches = [
            b
            for b in unit.get("buffs_constant", []) + unit.get("buffs", [])
            if b["name"] == name
        ]
        duration = 0.0
        if name in required:
            if len(matches) != 1:
                raise ValueError(f"missing or repeated {name}")
            buff = matches[0]
            if (
                buff["spell"] != spell
                or buff["duration"] != 120
                or buff["uptime"] != 100
                or not isclose(buff["default_value"], magnitude)
            ):
                raise ValueError(f"unexpected {name} aura")
            duration = buff["uptime"]
        elif matches:
            raise ValueError(f"unrequested {name}")
        durations[name + "_pct"] = duration
    return durations


def extract(info, mode, opts, data):
    sim = data["sim"]
    options = sim["options"]
    if (
        data["version"] != "1210-01"
        or data["git_revision"] != "18428cd"
        or options["iterations"] != N + 1
        or options["threads"] != 1
        or options["deterministic"]
        or options["seed"] != SEED
        or options["fight_style"] != "Patchwerk"
        or options["max_time"] != 120
        or not options["fixed_time"]
        or options["vary_combat_length"] != 0
        or options["desired_targets"] != 1
    ):
        raise ValueError("unexpected SimC settings")
    (actor,) = sim["players"]
    (target,) = sim["targets"]
    if (
        actor["specialization"] != "Fury Warrior"
        or actor["level"] != 90
        or not actor["name"].startswith("DpsControl")
        or "talents=" + actor["talents"] not in opts
        or actor["temporary_enchant"] != OILS
        or tuple(actor[k] for k in CONSUMABLES)
        != (DEFAULT if mode == "native" else ("disabled",) * 4)
    ):
        raise ValueError("unexpected actor or consumables")
    if info["cmd"]:
        actual = actor["gear"][info["cmd"].split("=")[0]]
        if (
            actual["id"] != info["item"]
            or actual["unknown_bonus_count"]
            or not actual["gildra_no_item_effects"]
        ):
            raise ValueError("unexpected swap")
    combat = actor["collected_data"]
    dps = combat["dps"]
    stats = combat["buffed_stats"]["stats"]
    if (
        stats["haste_rating"] != info["haste"]
        or dps["count"] != N
        or not 0 < dps["mean"] < float("inf")
        or not 0 < dps["mean_std_dev"] < float("inf")
    ):
        raise ValueError("unexpected rating or sample")
    potion = [b["uptime"] for b in actor["buffs"] if b["name"] == "lights_potential"]
    if potion != ([25.0] if mode == "native" else []):
        raise ValueError("unexpected potion window")
    return dict(
        **{k: v for k, v in info.items() if k != "cmd"},
        mode=mode,
        dps=dps["mean"],
        se=dps["mean_std_dev"],
        n=N,
        seed=SEED,
        attack_power=stats["attack_power"],
        mastery_rating=stats["mastery_rating"],
        versatility=stats["damage_versatility"],
        uptime_pct=uptime(actor["buffs"], 1),
        crit_rating=stats["crit_rating"],
        versatility_rating=stats["versatility_rating"],
        mastery_pct=stats["mastery_pct"],
        **passive_uptimes(mode, actor, target),
        potion_pct=sum(potion),
        enrage_pct=sum(b["uptime"] for b in actor["buffs"] if b["name"] == "enrage"),
        venomcursed_pct=sum(
            b["uptime"] for b in actor["buffs"] if b["name"] == "venomcursed_ascendance"
        ),
    )


def compare_baseline(rows):
    docs = Path(__file__).resolve().parents[2] / "docs/gildra-engine"
    (native,) = (r for r in rows if r["case"] == "base" and r["mode"] == "native")
    with (docs / "fury-raid-m67.csv").open() as f:
        (control,) = (r for r in csv.DictReader(f) if r["disabled"] == "native")
    if any(
        str(native[k]) != v
        for k, v in control.items()
        if k not in ("disabled", "loss_pct")
    ):
        raise ValueError("M67 native control changed")
    with (docs / "fury-lust-simc-m68.csv").open() as f:
        baseline = [r for r in csv.DictReader(f) if r["lust"] == "1"]
    for row, control in zip(
        (r for r in rows if r["mode"] == "lust"), baseline, strict=True
    ):
        if any(
            str(row[key]) != value for key, value in control.items() if key != "lust"
        ):
            raise ValueError("M68 paired control changed")


def measure(root, output, workers):
    rows = [extract(*job) for job in jobs(root, output, workers)]
    compare_baseline(rows)
    with output.open("w") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=lambda s: Path(s).resolve())
    p.add_argument("output", type=Path)
    p.add_argument("--workers", type=int, default=4, choices=range(1, 5))
    measure(**vars(p.parse_args()))
