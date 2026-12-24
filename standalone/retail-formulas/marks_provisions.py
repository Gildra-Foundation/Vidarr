"""Static stat deltas for the four permanent MID2 Sentinel consumables."""

from pathlib import Path
import json
import re
import tempfile
import subprocess
import marks_weapons as w

PROFILE = Path("tests/marks_mid2_stock.simc")
OPTIONS = dict(line.split("=", 1) for line in PROFILE.read_text().splitlines())
KEYS = ("temporary_enchant", "flask", "food", "augmentation", "potion")
DATA = Path("data/marks_provisions.json")


def read_profile(sim):
    # Isolate each buff at t=0. The log reports raw stat grants, before
    # class modifiers and rounding. Oil is part of the weapon itself.
    effects = {}
    for key in KEYS[:4]:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "actor.json"
            trace = subprocess.run(
                [
                    sim,
                    str(PROFILE),
                    *[k + "=disabled" for k in KEYS if k != key],
                    "debug=1",
                    "iterations=1",
                    "seed=3",
                    "max_time=120",
                    "vary_combat_length=0",
                    "optimal_raid=0",
                    "fixed_time=1",
                    f"json2={out}",
                ],
                capture_output=True,
                check=True,
                text=True,
            ).stdout
            doc = json.loads(out.read_text())
        actor = doc["sim"]["players"][0]
        if doc["git_revision"] != w.REVISION or actor[key] != OPTIONS[key]:
            raise ValueError(key)
        grants = re.findall(
            r"^0\.000 MID2_Hunter_Marksmanship gains (\d+)\.00 (\w+) \(temporary\)",
            trace,
            re.M,
        )
        if key == KEYS[0]:
            base = json.loads(w.CACHE.read_text())["bows"][0]
            actual = w.weapon(actor["gear"]["main_hand"], 8041)
            if actual["item"] != base["item"] or grants:
                raise ValueError(("Unexpected temporary enchant", actual, base, grants))
            delta = [a - b for a, b in zip(actual["stats"], base["stats"], strict=True)]
        else:
            ((amount, stat),) = grants
            delta = [0] * len(w.FIELDS)
            delta[w.FIELDS.index(stat)] = int(amount)
        effects[OPTIONS[key]] = delta
    return dict(revision=w.REVISION, fields=list(w.FIELDS), effects=effects)


def load():
    data = json.loads(DATA.read_text())
    effects = data["effects"]
    if (
        data["revision"] != w.REVISION
        or data["fields"] != list(w.FIELDS)
        or set(effects) != {OPTIONS[k] for k in KEYS[:4]}
    ):
        raise ValueError("Stale consumable cache")
    for row in effects.values():
        if (
            len(row) != len(w.FIELDS)
            or not any(row)
            or any(type(x) != int or x < 0 for x in row)
        ):
            raise ValueError("Invalid stat grant")
    return effects


def bonuses(effects, stage):
    if stage not in range(5):
        raise ValueError("Unsupported static consumables")
    return [
        sum(effects[OPTIONS[k]][i] for k in KEYS[:stage]) for i in range(len(w.FIELDS))
    ]


if __name__ == "__main__":
    import sys

    DATA.write_text(json.dumps(read_profile(sys.argv[1]), indent=2) + "\n")
    print(bonuses(load(), 4))
