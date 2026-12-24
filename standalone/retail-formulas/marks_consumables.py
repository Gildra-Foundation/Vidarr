"""SimC stock MID2 Sentinel controls with cumulative consumable effects."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import subprocess
import tempfile

import marks_accessories as h
from marks_accessories import a, m, w, z

PROFILE = Path("tests/marks_mid2_stock.simc")
OPTIONS = dict(line.split("=", 1) for line in PROFILE.read_text().splitlines())
KEYS = ("temporary_enchant", "flask", "food", "augmentation", "potion")
REFERENCE = Path("tests/marks_mid2_consumables.json")
SEED = 355000000
WIDTH = len(w.BOWS)
CASES = [(0, stage) for stage in range(1, 4)] + [(k, 4) for k in range(WIDTH)]


def native(sim, bow, n, seed, stage):
    if stage not in range(6):
        raise ValueError("Invalid stage")
    weapon = bow["item"] + ",enchant_id=8041"
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "report.json"
        subprocess.run(
            [
                sim,
                str(PROFILE),
                "main_hand=" + weapon,
                *[k + "=disabled" for k in KEYS[stage:]],
                "max_time=120",
                "distance=40",
                f"iterations={n+1}",
                f"seed={seed}",
                "queue_lag=0",
                "optimal_raid=0",
                "vary_combat_length=0",
                "fixed_time=1",
                "threads=1",
                f"json2={path}",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        doc = json.loads(path.read_text())
    actor = doc["sim"]["players"][0]
    if (
        doc["git_revision"] != w.REVISION
        or actor["talents"] != OPTIONS["talents"]
        or actor["race"] != "dwarf"
        or doc["sim"]["options"]["seed"] != seed
        or actor["collected_data"]["dps"]["count"] != n
        or any(
            actor[k] != (OPTIONS[k] if j < stage else "disabled")
            for j, k in enumerate(KEYS)
        )
    ):
        raise ValueError("Unexpected stock profile")
    return actor


def sample(sim, cache, k, n, seed, stage=4):
    bow = cache["bows"][k]
    actor = native(sim, bow, n, seed, stage)
    gear = actor["gear"]
    actual = w.weapon(gear["main_hand"], 8041)
    if stage:
        actual["stats"][1] -= 16
        actual["stats"][2] -= 16
    expected = {**cache["rest"], **h.slots(2)}
    if actual != bow or {
        k: v["encoded_item"] for k, v in gear.items() if k != "main_hand"
    } != {k: v["item"] for k, v in expected.items()}:
        raise ValueError("Unexpected stock items or oil")
    row = m.summarize(actor, cache, bow, n, seed, 8041, h.slots(2), w.NAMES + h.EXTRA)
    b = actor["collected_data"]["buffed_stats"]
    return dict(
        **row,
        trinkets=2,
        stage=stage,
        stats=[b["attribute"]["agility"], *[b["stats"][k] for k in w.FIELDS[1:]]],
    )


def verify_profile(sim, cache):
    for k in range(WIDTH):
        seed = SEED - 100 + k
        result = sample(sim, cache, k, 20, seed, 0)
        control = h.sample(sim, cache, k, 20, seed, 2)
        if any(result[key] != v for key, v in control.items()):
            raise ValueError(
                (
                    "Different stock actions",
                    k,
                    [key for key, v in control.items() if result[key] != v],
                )
            )


def capture(sim, cache):
    with ThreadPoolExecutor(4) as pool:
        rows = list(
            pool.map(
                lambda i: sample(sim, cache, CASES[i][0], w.N, SEED + i, CASES[i][1]),
                range(len(CASES)),
            )
        )
    REFERENCE.write_text(json.dumps(rows, indent=2, allow_nan=False) + "\n")
