"""Audit class and hero starter grants against Live SimC initialization."""

import csv
import re
import subprocess
import sys
from compile import catalog
from source import BUILD, LEVEL, REVISION


def probe(sim, name, hero, entry):
    actor, role = (
        name.lower()
        .replace("death_knight", "deathknight")
        .replace("demon_hunter", "demonhunter")
        .split("_", 1)
    )
    result = subprocess.run(
        [
            sim,
            f"{actor}=Probe",
            *(
                ["main_hand=bellamys_final_judgement,id=249277,bonus_id=12806/13335"]
                if actor == "deathknight"
                else []
            ),
            f"level={LEVEL}",
            f"spec={role}",
            f"hero_talents={entry}:1",
            "actions=wait,sec=1",
            "iterations=1",
            "max_time=1",
            "vary_combat_length=0",
            "threads=1",
            "debug=1",
            "seed=44470",
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    log = result.stdout + result.stderr
    if BUILD + " Live" not in log or f"git build HEAD {REVISION}" not in log:
        raise ValueError(log[:400])
    if result.returncode:
        raise RuntimeError((name, entry, log[:230], log[-425:]))
    trees = list(
        map(int, re.findall(r"Player 'Probe' activating sub tree .*? \((\d+)\)", log))
    )
    if trees != [hero] or f"entry={entry} rank=1/" not in log:
        raise ValueError((name, entry, hero, trees))
    return sorted(
        map(
            int,
            re.findall(
                r"Player 'Probe' granted free .*? talent .*? entry=(\d+)\)", log
            ),
        )
    )


def main(sim):
    meta, _, talents, _ = catalog()
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(["spec", "hero", "entry", "status", "free", "eligible"])
    for key, (_, name) in meta["specs"].items():
        spec = int(key)
        for hero in sorted(
            t["hero"] for t in talents if t["tree"] == 4 and spec in t["specs"]
        ):
            entry = next(
                t["entry"]
                for t in talents
                if t["tree"] == 3
                and t["hero"] == hero
                and t["spell"]
                and spec in t["specs"]
                and spec not in t["granted"]
            )
            free = probe(sim, name, hero, entry)
            expected = sorted(t["entry"] for t in talents if spec in t["granted"])
            if free != expected:
                raise ValueError((name, hero, free, expected))
            eligible = sorted(
                t["entry"]
                for t in talents
                if t["entry"] in free and t["hero"] in (0, hero) and spec in t["specs"]
            )
            out.writerow(
                [
                    spec,
                    hero,
                    entry,
                    "ok",
                    " ".join(map(str, free)),
                    " ".join(map(str, eligible)),
                ]
            )


if __name__ == "__main__":
    main(sys.argv[1])
