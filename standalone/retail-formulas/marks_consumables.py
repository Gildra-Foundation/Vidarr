"""SimC stock MID2 Sentinel controls with cumulative consumable effects."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import subprocess
import tempfile

import marks_accessories as h
from marks_accessories import a, m, w, z

from marks_provisions import PROFILE, OPTIONS, KEYS, load, bonuses

REFERENCE = Path("tests/marks_mid2_consumables.json")
SEED = 355000000
WIDTH = len(w.BOWS)
CASES = [(0, stage) for stage in range(1, 4)] + [(k, 4) for k in range(WIDTH)]


def native(sim, bow, n, seed, stage, pair):
    if stage not in range(6):
        raise ValueError("Invalid stage")
    armor = m.gear_for(pair)
    weapon = bow["item"] + ",enchant_id=8041"
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "report.json"
        subprocess.run(
            [
                sim,
                str(PROFILE),
                "main_hand=" + weapon,
                *[
                    k + "=" + armor[k]
                    for k in ("finger1", "finger2")
                    if armor[k] != OPTIONS[k]
                ],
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


def sample(sim, cache, k, n, seed, stage=4, pair=m.RINGS[0]):
    bow = cache["bows"][k]
    actor = native(sim, bow, n, seed, stage, pair)
    gear = actor["gear"]
    actual = w.weapon(gear["main_hand"], 8041)
    if stage:
        actual["stats"] = [
            x - y for x, y in zip(actual["stats"], bonuses(load(), 1), strict=True)
        ]
    expected = {**m.gear_for(pair), **{k: v["item"] for k, v in h.slots(2).items()}}
    if (
        actual != bow
        or {k: v["encoded_item"] for k, v in gear.items() if k != "main_hand"}
        != expected
    ):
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


def extras(stage):
    return {**h.slots(2), "provisions": {"stats": bonuses(load(), stage)}}


def score(cache, keys, n, seed, stage=4, sources=False):
    return m.score_gear(
        cache,
        [h.GRID[k] for k in keys],
        n,
        seed,
        sources,
        extras(stage),
        h.EXTRA,
        OPTIONS["talents"],
    )


def diagnostics(cache):
    rows = []
    for stage in range(1, 5):
        keys = range(WIDTH) if stage == 4 else [0]
        rows.extend(score(cache, keys, w.N, 356000000 + stage, stage, True))
    return rows


# Independent streams for the bow that exceeded the lining uptime gate.
REPEAT = Path("tests/marks_mid2_consumables_repeat.json")
BOW = w.BOWS.index(263924)
REPEATS = 4
REPEAT_SEED = 357000000


def capture_repeats(sim, cache):
    with ThreadPoolExecutor(4) as pool:
        rows = list(
            pool.map(
                lambda j: sample(sim, cache, BOW, w.N, REPEAT_SEED + j), range(REPEATS)
            )
        )
    REPEAT.write_text(json.dumps(rows, indent=2, allow_nan=False) + "\n")


def validate_stats(cache, row, k, stage):
    stats = w.totals(
        dict(cache, rest={**cache["rest"], **extras(stage)}), cache["bows"][k]
    )
    agi, crit, haste, mastery, vers = stats
    # Independent level-90 dwarf snapshot, before any temporary procs.
    expected = [
        int((618 + agi) * 1.03 * 1.05),
        round(crit * 1.04),
        haste,
        mastery,
        vers,
    ]
    if row["stage"] != stage or row["stats"] != expected:
        raise ValueError(("Wrong starting stats", k, stage, expected, row["stats"]))


def compare(cache, actual, ref):
    for (k, stage), row in zip(CASES, ref, strict=True):
        validate_stats(cache, row, k, stage)
    cumulative = h.compare(actual[:4], ref[:4], 2, SEED, ids=[w.BOWS[0]] * 4)
    bows = z.compare_controls(actual[3:], ref[3:], SEED + 3, w.NAMES + h.EXTRA)
    print("Cumulative", cumulative, "Bows", bows)
    return h.compare(actual[3:], ref[3:], 2, SEED + 3)


def compare_repeat(cache, actual, ref):
    if len(ref) != REPEATS:
        raise ValueError("Missing repeat")
    for x, y in zip(actual, ref, strict=True):
        validate_stats(cache, y, BOW, 4)
        print(
            y["seed"],
            x["lining_uptime"] - y["lining_uptime"],
            100 * (x["dps"] / y["dps"] - 1),
        )
    # These are repeated measurements of one loadout, not gear gains.
    h.compare(actual, ref, 2, REPEAT_SEED, ids=[w.BOWS[BOW]] * REPEATS)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--sim")
    parser.add_argument("--repeat", action="store_true")
    args = parser.parse_args()
    cache = m.load()
    if args.repeat:
        if args.sim:
            capture_repeats(args.sim, cache)
        actual = [
            score(cache, [BOW], w.N, 358000000 + j, 4, True)[0] for j in range(REPEATS)
        ]
        compare_repeat(cache, actual, json.loads(REPEAT.read_text()))
    else:
        if args.sim:
            verify_profile(args.sim, cache)
            capture(args.sim, cache)
        compare(cache, diagnostics(cache), json.loads(REFERENCE.read_text()))
