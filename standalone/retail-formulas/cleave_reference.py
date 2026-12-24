"""Live Slayer AoE priorities restricted to the weapon control's available actions."""

import csv
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
from charge_reference import talents
from rage_reference import reference
from slayer_reference import priorities

CASES = [(n, t) for t in (0, 1, 2, 3, 4) for n in (2, 3, 5, 6, 9, 24)]


def actions(t, execute=False, storm=False, odyn=False):
    spec = talents(0)
    if t:
        spec += "/improved_whirlwind:1"
    if t in (2, 3):
        spec += "/meat_cleaver:1" if t == 2 else "/carving_blades:1"
    args = [spec, "actions=auto_attack", "actions+=/run_action_list,name=slayer_aoe"]
    with Path("apl.tsv").open() as f:
        for r in csv.DictReader(f, delimiter="\t"):
            if (
                r["spec"] == "72"
                and r["list"] == "slayer_aoe"
                and r["action"]
                in {
                    "bloodbath",
                    "crushing_blow",
                    "bloodthirst",
                    "raging_blow",
                    "rampage",
                    "whirlwind",
                    "recklessness",
                    *({"execute"} if execute else set()),
                    *({"bladestorm", "storm_bolt"} if storm else set()),
                    *({"odyns_fury"} if odyn else set()),
                }
            ):
                opt = "" if r["options"] == "-" else "," + r["options"]
                args.append(f'actions.slayer_aoe{r["mode"]}/{r["action"]}{opt}')
    return args


def scenario(n, t, waves, execute=False, storm=False, odyn=False, first=10):
    args = actions(t, execute, storm, odyn)
    if t == 4:
        args.append("class_talents=storm_of_blood:1")
    if not waves:
        return [*args, f"desired_targets={n}"]
    return [
        *args[:2],
        "actions+=/run_action_list,name=slayer,if=active_enemies=1",
        "actions+=/run_action_list,name=slayer_aoe,if=active_enemies>1",
        *priorities(True, execute, odyn, storm)[2:],
        *args[3:],
        f"raid_events=/adds,count={n-1},first={first},cooldown=30,cooldown_stddev=0,duration=15,duration_stddev=0,health=1000000000",
    ]


def run(i, trials=3000, waves=False):
    n, t = CASES[i]
    d = reference(
        (90, 0),
        extra=scenario(n, t, waves),
        seed_offset=(43000000 if waves else 41000000) + i,
        trials=trials,
    )
    return dict(
        targets=n,
        talent=t,
        rend=d.get("rend", 0),
        **{
            k: d[k]
            for k in (
                "seed",
                "dps",
                "se",
                "auto",
                "bt",
                "rb",
                "rampage",
                "dot",
                "whirlwind",
                "spins",
                "rampages",
                "rage",
                "enrage",
            )
        },
    )


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        rows = list(
            pool.map(
                lambda i: run(i, waves=sys.argv[2:] == ["--waves"]), range(len(CASES))
            )
        )
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
