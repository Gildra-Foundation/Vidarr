"""Movement contained within melee range. Check native SimC movement and Rust traces."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import gem_grid as g
from rage_reference import reference

SCHEDULE = Path("tests/melee_movement.txt")
OUT = Path("tests/melee_movement.json")
MOVEMENT = "raid_events+=/movement,first=10,cooldown=30,distance=2.8"
CASES = [("MID1", 2), ("MID1", 19), ("MID2", 0), ("MID2", 17)]


def arguments(case):
    profile, i = case
    batch = g.PROFILES[profile]
    gem, *hands = g.rows(profile)[i]
    if profile == "MID1":
        args = batch.args_for(("raid_random", *hands))
        args.extend(
            s
            for s in batch.PROFILE.read_text().splitlines()
            if s.startswith(("trinket1=", "trinket2="))
        )
    else:
        args = batch.options(batch.ROWS.index(tuple(hands)))
    return [g.amethyst.replace(v, gem) for v in args]


def simulate(case, trials=3000, seed_offset=29000000):
    profile, i = case
    args = arguments(case)
    d = reference(
        (150, 0),
        extra=[*args, MOVEMENT],
        seed_offset=seed_offset + CASES.index(case),
        native=True,
        unhinged=True,
        export_talents=True,
        equipped=True,
        voidclaw=profile == "MID1",
        lining=True,
        trials=trials,
    )
    if (
        "talents=" + d["talents"] not in args
        or d["movement_starts"] != 5
        or not 0 < d["movement"] < 2
    ):
        raise ValueError((case, d["movement_starts"], d["movement"]))
    return dict(
        case=case,
        n=trials,
        **{
            k: d[k]
            for k in (
                "seed",
                "ratings",
                "movement",
                "movement_starts",
                "dps",
                "se",
                "swings",
            )
        }
    )


def report(data, *, refined=False):
    cases = CASES[:2] if refined else CASES
    values = []
    for case, d in zip(cases, data, strict=True):
        profile, i = case
        line = list(g.lines(profile))[i]
        if (
            tuple(d["case"]) != case
            or d["ratings"] != list(map(float, line.split()[:4]))
            or d["n"] != (10000 if refined else 3000)
            or d["seed"]
            != (31000000 if refined else 29000000) + 793150 + CASES.index(case)
            or d["movement_starts"] != 5
        ):
            raise ValueError(case)

        def run(*extra):
            flag = "--trinket-effects" if profile == "MID1" else "--mid2"
            return subprocess.check_output(
                [
                    "target/release/examples/rage_search",
                    "1",
                    "10000" if refined else "1600",
                    "32000000" if refined else "30000000",
                    "--native",
                    "150",
                    *extra,
                    flag,
                    str(g.PROFILES[profile].PROFILE),
                ],
                input=line,
                text=True,
            )

        mobile = run("--phases", str(SCHEDULE))
        if mobile != run():
            raise ValueError("Movement within reach changed damage")
        dps = float(mobile.split()[0])
        error = 100 * (dps / d["dps"] - 1)
        print(case, dps, d["dps"], error)
        values.append((dps, d["dps"]))
        if len(values) % 2 == 0:
            print("gain pp", 100 * (dps / values[-2][0] - d["dps"] / values[-2][1]))
        if not abs(error) <= 0.5:
            raise ValueError(case)


if __name__ == "__main__":
    refined = Path("tests/melee_mid1_repeat.json")
    if "--repeat" in sys.argv:
        with ThreadPoolExecutor(2) as pool:
            result = list(
                pool.map(lambda case: simulate(case, 10000, 31000000), CASES[:2])
            )
        refined.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    elif len(sys.argv) > 1:
        with ThreadPoolExecutor(4) as pool:
            result = list(pool.map(simulate, CASES))
        OUT.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    report(json.loads(OUT.read_text()))
    if refined.exists():
        report(json.loads(refined.read_text()), refined=True)
