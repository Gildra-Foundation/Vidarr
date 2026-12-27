"""M81. Audit Ancestral Call on the archived Slayer and two synthetic rating checks."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from math import isclose, trunc
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from .fury_build import Native
from .fury_provisions import one, query
from .fury_report import write
from .fury90_import import archive
from .fury90_jade_native import armory_commands, verify_changes
from .fury90_native import args, validate, FIGHTS, SEED, RATINGS
from .market_set_spells import scaling

DRIVER = 274738
BUFFS = (274739, 274740, 274741, 274742)
CASES = (
    ("off", FIGHTS, (751, 707, 1161, 309)),
    ("on", FIGHTS, (751, 707, 1161, 309)),
    ("armory_off", FIGHTS, (599, 976, 1174, 181)),
    ("armory_on", FIGHTS, (599, 976, 1174, 181)),
    ("tie", 100, (1100, 1100, 1100, 1100)),
    ("dr_cap", 100, (11000, 12000, 13000, 14000)),
)


def derive(binary):
    spells = query(binary, 90, [DRIVER, *BUFFS])
    budget = scaling(binary.parent.parent)[89]
    epsilon = float(
        one(
            (binary.parent / "buff/buff.hpp").read_text(),
            r"stat_fp_epsilon = ([\d.e-]+);",
        )
    )
    cooldown = int(one(spells[DRIVER], r"^Cooldown +: (\d+) seconds"))
    for spell, label in zip(BUFFS, ("Crit", "Haste", "Mastery", "Vers"), strict=True):
        block = spells[spell]
        scaled, coeff = map(
            float, one(block, r"Scaled Value: ([\d.]+) \(coefficient=([\d.]+)\)")
        )
        if (
            f"Rating: {label} |" not in block
            or "Modify Rating (189) | Scaling Class: Primary Attribute (-1)"
            not in block
            or int(one(block, r"^Duration +: (\d+) seconds")) != 15
            or not isclose(budget * coeff, scaled, abs_tol=0.0001)
            or (cooldown, coeff, budget, epsilon, trunc(budget * coeff + epsilon))
            != (120, 1.716, 131.0804863, 0.001, 224)
        ):
            raise ValueError(f"unexpected Live scaling for {spell}")


def check_trace(log):
    # The first white hit and Charge have already landed when the buff starts.
    order = [
        "performs Action 'auto_attack_mh'",
        "performs Action 'charge_impact'",
        "performs Action 'ancestral_call' (274738)",
        "gains 224.00",
        "performs Action 'recklessness'",
    ]
    first = "\n".join(line for line in log.splitlines() if line.startswith("0.000 "))
    stat = one(first, r"gains 224\.00 ((?:crit|mastery)_rating) \(temporary\)")
    positions = [first.index(event) for event in order]
    if (
        positions != sorted(positions)
        or f"15.000 ArchiveSlayer loses 224.00 {stat} (temporary)" not in log
    ):
        raise ValueError("unexpected racial window")


def opening(player, enabled):
    actions = ["auto_attack", "charge"]
    if enabled:
        actions.append("ancestral_call")
    actions.extend(("recklessness", "potion", "rampage"))
    events = player["collected_data"]["action_sequence"][: len(actions)]
    if [(a["name"], a["time"]) for a in events] != [(name, 0) for name in actions]:
        raise ValueError("unexpected pull order")
    if enabled and events[2]["id"] != DRIVER:
        raise ValueError("unexpected racial")


def counts(buffs, ratings, n, enabled):
    chosen = (
        sorted(range(4), key=ratings.__getitem__, reverse=True)[:2] if enabled else []
    )
    starts = [0] * 4
    for b in buffs:
        if b.get("spell") not in BUFFS:
            continue
        i = BUFFS.index(b["spell"])
        count = round(n * b["start_count"])
        if (
            starts[i]
            or i not in chosen
            or count <= 0
            or b["duration"] != 15
            or not isclose(b["start_count"], count / n)
            or not isclose(b["expire_count"], count / n)
            or not isclose(b["uptime"], 12.5 * count / n)
        ):
            raise ValueError("inconsistent Ancestral Call buff")
        starts[i] = count
    if sum(starts) != n * enabled or any(not starts[i] for i in chosen):
        raise ValueError("unexpected racial selection")
    return starts


def extract(case, report, baseline, differences, commands):
    name, n, ratings = case
    enabled = not name.endswith("off")
    sim = report["sim"]
    (p,) = sim["players"]
    data = p["collected_data"]
    (control,) = baseline["sim"]["players"]
    if name.startswith("armory_"):
        verify_changes(control["gear"], p["gear"], differences, commands)
    elif p["gear"] != control["gear"]:
        raise ValueError("unmatched gear")
    for field in (
        "talents",
        "race",
        "level",
        "food",
        "flask",
        "potion",
        "augmentation",
        "temporary_enchant",
    ):
        if p[field] != control[field]:
            raise ValueError(f"unmatched {field}")
    if (
        sim["options"]["iterations"] != n + 1
        or any(
            sim["options"][k] != baseline["sim"]["options"][k]
            for k in (
                "seed",
                "threads",
                "fight_style",
                "max_time",
                "fixed_time",
                "vary_combat_length",
                "desired_targets",
                "optimal_raid",
                "dbc",
            )
        )
        or data["fight_length"]["min"] != 120
        or data["fight_length"]["max"] != 120
        or tuple(data["buffed_stats"]["stats"][s] for s in RATINGS) != ratings
        or data["dps"]["count"] != n
    ):
        raise ValueError("unexpected conditions")
    opening(p, enabled)
    calls = sum(
        s["num_executes"]["sum"] for s in p["stats"] if s["name"] == "ancestral_call"
    )
    if calls != n * enabled:
        raise ValueError("unexpected casts at 120 s")
    selections = counts(p["buffs"], ratings, n, enabled)
    return dict(
        case=name,
        fights=n,
        seed=SEED,
        dps=data["dps"]["mean"],
        se=data["dps"]["mean_std_dev"],
        calls=int(calls),
        **dict(zip(RATINGS, ratings, strict=True)),
        **{
            k.removesuffix("_rating") + "_calls": v
            for k, v in zip(RATINGS, selections, strict=True)
        },
    )


def run(root, output, workers):
    binary = Native.ENCHANTS.executable(root)
    Native.ENCHANTS.verify(binary)
    derive(binary)
    profile, items, consumes = archive()
    commands = armory_commands(items)
    work = root / "m81/maghar"
    work.mkdir(parents=True, exist_ok=True)

    def simulate(case, trace=False):
        name, n, ratings = case
        extra = list(commands.values()) if name.startswith("armory_") else []
        if name.endswith("off"):
            extra.append("skip_actions=ancestral_call")
        if name in ("tie", "dr_cap"):
            # Synthetic diagnostics only. gear_* is before the 165 mastery flask.
            extra = [
                f"gear_{key}={value - (165 if key=='mastery_rating' else 0)}"
                for key, value in zip(RATINGS, ratings, strict=True)
            ]
        with TemporaryDirectory(dir=work) as folder:
            path = Path(folder)
            (path / "actor.simc").write_text(profile)
            if trace:
                extra.append("log=1")
            result = subprocess.run(
                [binary, "actor.simc", *extra, *args(n, SEED)],
                cwd=path,
                capture_output=True,
                check=True,
                timeout=300,
            )
            if trace:
                check_trace(result.stdout.decode())
            return json.loads((path / "report.json").read_bytes())

    simulate(("on", 1, CASES[1][2]), trace=True)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        reports = list(pool.map(simulate, CASES))
    baseline = reports[1]
    differences = validate(baseline, profile, items, consumes)["differences"]
    rows = [
        extract(case, report, baseline, differences, commands)
        for case, report in zip(CASES, reports, strict=True)
    ]
    write(output, rows)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=lambda s: Path(s).resolve())
    p.add_argument("output", type=Path)
    p.add_argument("--workers", type=int, choices=(1, 2), default=2)
    run(**vars(p.parse_args()))
