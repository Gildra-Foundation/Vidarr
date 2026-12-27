"""Isolate five Armory rating corrections on the unchanged level-90 SimC baseline."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess

from .fury81_combat import args, SEED
from .fury90_import import options, archive
from .fury90_native import RATINGS, FIGHTS, validate
from .fury_build import Native
from .fury90_jade import evidence, PIECES, ARMORY

SUFFIX = dict(
    zip(
        ("STRENGTH", "STAMINA", *ARMORY),
        ("strint", "sta", "crit", "haste", "mastery", "vers"),
        strict=True,
    )
)


def armory_commands(items):
    """Apply to archived gear only, before any market slot replacements."""
    evidence(items)
    commands = {}
    for slot in PIECES:
        item = items[slot]
        stats = [
            (v["type"]["type"], v["value"])
            for v in item["stats"]
            if not v.get("is_negated")
        ]
        hybrid = [
            v["value"]
            for v in item["stats"]
            if v["type"]["type"] == "INTELLECT" and v.get("is_negated")
        ]
        values = dict(stats)
        if (
            len(stats) != 4
            or len(values) != 4
            or not {"STRENGTH", "STAMINA"} <= values.keys()
            or not values.keys() <= SUFFIX.keys()
            or hybrid != [values["STRENGTH"]]
            or any(type(v) is not int or v < 1 for v in values.values())
        ):
            raise ValueError("unverified Armory stats")
        encoded = "_".join(f"{n}{SUFFIX[key]}" for key, n in stats)
        commands[slot] = slot + "=" + options(slot, item) + ",stats=" + encoded
    return commands


def controls(items):
    bare = {}
    equivalent = {}
    for slot, (item_id, _, examples) in PIECES.items():
        item = items[slot]
        bare[slot] = f'{slot}=,id={item_id},ilevel={item["level"]["value"]}'
        equivalent[slot] = (
            slot + "=" + options(slot, item) + f",redirected_base_stats={examples[0]}"
        )
    return {
        "base": {},
        "fixed": armory_commands(items),
        "bare": bare,
        "equivalent": equivalent,
    }


def verify_changes(before, after, ratings, commands):
    if set(before) != set(after) or not PIECES.keys() <= before.keys():
        raise ValueError("unexpected slots")
    for slot, old in before.items():
        actual = after[slot]
        if slot not in PIECES:
            if old != actual:
                raise ValueError(f"unintended change in {slot}")
            continue
        vector = list(old["gildra_applied_stats_v1"])
        if len(vector) != 46 or vector[27:31] != ratings[slot]["simc"]:
            raise ValueError("unexpected base ratings")
        vector[27:31] = ratings[slot]["armory"]
        expected = {k: v for k, v in old.items() if k not in RATINGS}
        for k, rating in zip(RATINGS, vector[27:31], strict=True):
            if rating:
                expected[k] = rating
        expected["gildra_applied_stats_v1"] = vector
        expected["encoded_item"] = old["name"] + commands[slot].split("=", 1)[1]
        if actual != expected:
            raise ValueError(f"unverified {slot} correction")


def compare(reports, data, commands):
    _, items, consumes = data
    base = validate(reports["base"], *data)
    ratings = evidence(items)
    if base["differences"] != ratings:
        raise ValueError("base does not reproduce DB2")
    players = {}
    for key in ("base", "fixed", "bare", "equivalent"):
        report = reports[key]
        sim = report["sim"]
        (p,) = sim["players"]
        players[key] = p
        # The short controls are for item identity only. Never use their DPS.
        settings = reports["base"]["sim"]["options"].copy()
        if key in ("bare", "equivalent"):
            settings["iterations"] = 4
        if (
            report["git_revision"] != "18428cd"
            or not report["no_networking"]
            or sim["options"] != settings
        ):
            raise ValueError("fight settings changed")
        if any(
            p[k] != players["base"][k]
            for k in ("race", "level", "role", "talents", "specialization", *consumes)
        ):
            raise ValueError("profile drift")
    original, corrected = players["base"], players["fixed"]
    verify_changes(original["gear"], corrected["gear"], ratings, commands["fixed"])
    stats = {k: v["collected_data"]["buffed_stats"] for k, v in players.items()}
    for control, reference in (("bare", "base"), ("equivalent", "fixed")):
        if stats[control] != stats[reference]:
            raise ValueError("stat control mismatch")
        for slot in PIECES:
            a = players[control]["gear"][slot]
            b = players[reference]["gear"][slot]
            if a["encoded_item"] != a["name"] + commands[control][slot].split("=", 1)[
                1
            ] or any(
                a[k] != b[k]
                for k in ("id", "ilevel", "set_id", "gildra_applied_stats_v1")
            ):
                raise ValueError("item control mismatch")
    for k in ("attribute", "resources"):
        if stats["base"][k] != stats["fixed"][k]:
            raise ValueError("unchanged fields differ")
    deltas = {"armor": 0, "attack_power": 0}
    for i, rating in enumerate(RATINGS):
        deltas[rating] = sum(
            row["armory"][i] - row["simc"][i] for row in ratings.values()
        )
    for k, delta in deltas.items():
        if stats["fixed"]["stats"][k] - stats["base"]["stats"][k] != delta:
            raise ValueError("unexpected final stat change")
    result = {"fights": FIGHTS, "seed": SEED, "ratings": RATINGS}
    for key in ("base", "fixed"):
        p = players[key]
        dps = p["collected_data"]["dps"]
        if dps["count"] != FIGHTS or not 0 < dps["mean"] < float("inf"):
            raise ValueError("invalid result")
        result[key] = dict(
            dps=dps["mean"],
            se=dps["mean_std_dev"],
            buffed=[stats[key]["stats"][k] for k in RATINGS],
        )
    result["difference_pct"] = 100 * (
        result["fixed"]["dps"] / result["base"]["dps"] - 1
    )
    return result


def paired(binary, folder):
    Native.ENCHANTS.verify(binary)
    data = archive()
    commands = controls(data[1])

    def run(key):
        target = folder / key
        target.mkdir(parents=True, exist_ok=False)
        (target / "base.simc").write_text(data[0])
        n = FIGHTS if key in ("base", "fixed") else 3
        subprocess.run(
            [binary, "base.simc", *commands[key].values(), *args(n, SEED)],
            cwd=target,
            capture_output=True,
            check=True,
            timeout=300,
        )
        return json.loads((target / "report.json").read_bytes())

    with ThreadPoolExecutor(max_workers=2) as pool:
        reports = dict(zip(commands, pool.map(run, commands), strict=True))
    return compare(reports, data, commands)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=lambda s: Path(s).resolve())
    parser.add_argument("folder", type=Path)
    a = parser.parse_args()
    print(json.dumps(paired(Native.ENCHANTS.executable(a.root), a.folder), indent=2))
