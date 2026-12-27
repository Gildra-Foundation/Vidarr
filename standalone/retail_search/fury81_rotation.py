"""One fixed native trajectory, independent of the Rust action implementation."""

import argparse
from hashlib import sha256
import json
from math import isclose, isfinite
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from .fury81_combat import args, SEED
from .fury81_probe import PROFILE, profile
from .fury_build import Native
from .fury_report import write

APL = Path(__file__).resolve().parents[1] / "retail-formulas/apl.tsv"
APL_HASH = "bef7663d7b18c9b0fa88053dd0a577e7b50b7a56ca02b06d6c48915333d1f2a0"
FILES = (
    "fury81-rotation-m87.csv",
    "fury81-rotation-damage-m87.csv",
    "fury81-rotation-buffs-m87.csv",
)
CONSUMES = {
    "potion": "lights_potential_2",
    "flask": "flask_of_the_magisters_2",
    "food": "harandar_celebration",
    "augmentation": "void_touched",
    "temporary_enchant": "main_hand:thalassian_phoenix_oil_2/off_hand:thalassian_phoenix_oil_2",
}


def priorities():
    rows = [
        r
        for r in APL.read_text().splitlines()
        if r.startswith("72\t") and r.split("\t")[2] in ("default", "thane")
    ]
    if sha256("\n".join(rows).encode()).hexdigest() != APL_HASH:
        raise ValueError("unverified single-target Fury APL")
    return {r.split("\t")[4] for r in rows}


def validate(report):
    sim = report["sim"]
    expected = dict(
        iterations=1,
        threads=1,
        max_time=120,
        vary_combat_length=0,
        fixed_time=True,
        seed=SEED,
        deterministic=0,
        optimal_raid=1,
        desired_targets=1,
        fight_style="Patchwerk",
    )
    if (
        report["git_revision"] != "18428cd"
        or not report["no_networking"]
        or any(sim["options"][k] != v for k, v in expected.items())
    ):
        raise ValueError("native settings changed")
    (actor,) = sim["players"]
    fields = dict(line.split("=", 1) for line in profile().splitlines())
    identity = dict(
        name=fields["warrior"],
        level=81,
        race="blood_elf",
        specialization="Fury Warrior",
        talents=fields["talents"],
    )
    if any(actor[k] != v for k, v in (identity | CONSUMES).items()):
        raise ValueError("actor changed")
    gear = actor["gear"]
    expected_gear = {k: v for k, v in fields.items() if ",id=" in v}
    if (
        len(gear) != 16
        or {k: v["encoded_item"] for k, v in gear.items()} != expected_gear
    ):
        raise ValueError("equipment changed")
    constants = {b["name"] for b in actor["buffs_constant"]}
    if (
        not {"battle_shout", "skyfury", "mark_of_the_wild", "berserker_stance"}
        <= constants
    ):
        raise ValueError("missing raid aura or stance")
    data = actor["collected_data"]
    stats = data["buffed_stats"]
    s = stats["stats"]
    if (
        stats["attribute"]["strength"],
        s["attack_power"],
        s["crit_rating"],
        s["haste_rating"],
        s["mastery_rating"],
        s["versatility_rating"],
    ) != (600, 630, 359, 240, 401, 31):
        raise ValueError("precombat snapshot changed")
    if data["fight_length"]["mean"] != 120 or data["dps"]["count"] != 1:
        raise ValueError("single 120-second sample required")
    return actor


def ms(value):
    result = round(value * 1000)
    if abs(result - value * 1000) > 1e-7:
        raise ValueError("sub-millisecond event")
    return result


def trace(data):
    actions = priorities()
    rows = []
    for i, step in enumerate(data["action_sequence"]):
        start = ms(step["time"])
        duration = ms(step.get("wait", 0))
        name = step.get("name", "wait")
        if not (0 <= start < 120000 and duration >= 0) or (
            rows and start < rows[-1]["ms"]
        ):
            raise ValueError("invalid action time")
        if (
            (duration > 0) != (name == "wait")
            or (name != "wait" and name not in actions)
            or step.get("queue_failed")
        ):
            raise ValueError("unexpected APL event")
        rage = step["resources"]["rage"]
        if not 0 <= rage <= step["resources_max"]["rage"] == 100:
            raise ValueError("rage out of bounds")
        active = sorted(f"{b['name']}={b['stacks']}" for b in step.get("buffs", []))
        rows.append(
            dict(
                index=i,
                ms=start,
                action=name,
                spell=step.get("id", ""),
                wait_ms=duration,
                rage=round(rage, 9),
                buffs=" ".join(active),
            )
        )
    if (
        sum(r["wait_ms"] for r in rows) != ms(data["waiting_time"]["mean"])
        or sum(r["action"] != "wait" for r in rows)
        != data["executed_foreground_actions"]["mean"]
    ):
        raise ValueError("incomplete action sequence")
    return rows


def damage(actor):
    rows = []

    def visit(stats, parent):
        for a in stats:
            key = parent + a["name"]
            # Compound amounts already include children such as Lightning Strike.
            amount = a.get("actual_amount", {}).get("mean", 0)
            if amount:
                if not isfinite(amount) or amount < 0 or a["type"] != "damage":
                    raise ValueError("invalid ability amount")
                rows.append(
                    dict(
                        source=key,
                        spell=a["id"],
                        damage=round(amount, 8),
                        dps=round(amount / 120, 8),
                    )
                )
            visit(a.get("children", []), key + "/")

    visit(actor["stats"], "")
    data = actor["collected_data"]
    for field, key in (("damage", "dmg"), ("dps", "dps")):
        if not isclose(
            sum(row[field] for row in rows), data[key]["mean"], rel_tol=0, abs_tol=1e-6
        ):
            raise ValueError("ability damage does not sum to player total")
    return rows


def effects(actor):
    rows = [
        dict(
            kind="buff",
            name=b["name"],
            spell=b["spell"],
            starts=b["start_count"],
            refreshes=b.get("refresh_count", 0),
            active_ms=ms(120 * b["uptime"] / 100),
        )
        for b in actor["buffs"]
    ]
    for proc in actor["procs"]:
        rows.append(
            dict(
                kind="proc",
                name=proc["name"],
                spell="",
                starts=proc["count"],
                refreshes="",
                active_ms="",
            )
        )
    return rows


def native(binary, debug):
    with TemporaryDirectory() as work:
        # args normally excludes the warmup from multi-iteration statistics.
        # With one iteration SimC exposes exactly the one foreground sequence.
        subprocess.run(
            [
                binary,
                PROFILE,
                *args(0, SEED),
                *(["debug=1", "output=debug.txt"] if debug else []),
            ],
            cwd=work,
            check=True,
            capture_output=True,
            timeout=60,
        )
        if debug:
            log = (Path(work) / "debug.txt").read_text()
            if "Player 'Fury81' activating sub tree Mountain Thane (id=61)" not in log:
                raise ValueError("inactive Mountain Thane")
        report = json.loads((Path(work) / "report.json").read_bytes())
    actor = validate(report)
    return trace(actor["collected_data"]), damage(actor), effects(actor)


def run(root, out):
    binary = Native.ENCHANTS.executable(root)
    Native.ENCHANTS.verify(binary)
    first = native(binary, False)
    if native(binary, True) != first:
        raise ValueError("native replay changed")
    out.mkdir(exist_ok=True, parents=True)
    for name, rows in zip(FILES, first, strict=True):
        write(out / name, rows)
    print(len(first[0]), len(first[1]), sum(row["dps"] for row in first[1]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("root", "out"):
        parser.add_argument(key, type=lambda s: Path(s).resolve())
    run(**vars(parser.parse_args()))
