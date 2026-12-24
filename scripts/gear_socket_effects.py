"""Reproduce the head socket comparisons from pinned SimC profiles."""

import hashlib
import json
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PROFILES = [
    f"{tier}_{spec}"
    for tier in ("MID1", "MID2")
    for spec in ("Warrior_Fury", "Death_Knight_Frost", "Mage_Fire")
]
GEMS = [0, *range(240966, 240972), 240982, 240983, 241142, 241143, 241144]
RUNS = {750: 1729012501, 2000: 1729012502}


def replace(text, gem):
    text, n = re.subn(
        r"^(head=[^\n]*?),gem_id=(?:240967|240983)(?=,|$)",
        lambda m: m[1] + (f",gem_id={gem}" if gem else ""),
        text,
        flags=re.M,
    )
    if n != 1:
        raise ValueError("unexpected head socket")
    return text


def measure(binary, text, gem, n):
    with tempfile.TemporaryDirectory() as path:
        root = Path(path)
        (root / "actor.simc").write_text(replace(text, gem))
        args = [
            binary,
            "actor.simc",
            "threads=1",
            "deterministic=1",
            "fixed_time=1",
            "max_time=120",
            "vary_combat_length=0",
            "desired_targets=1",
            "fight_style=Patchwerk",
            f"iterations={n}",
            f"seed={RUNS.get(n,1729012500)}",
            "json=result.json,version=2",
        ]
        result = subprocess.run(
            args,
            cwd=root,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=240,
        )
        if result.returncode:
            raise RuntimeError(result.stderr.decode()[-800:])
        report = json.loads((root / "result.json").read_text())
        sim = report["sim"]
        if (
            report["version"],
            report["git_revision"],
            sim["options"]["iterations"],
            len(sim["players"]),
        ) != ("1210-01", "18428cd", n, 1):
            raise ValueError("unexpected native report")
        p = sim["players"][0]
        head = p["gear"]["head"]
        if head["socket_colors"] != [7, 0, 0] or re.findall(
            r"gem_id=([^,]+)", head["encoded_item"]
        ) != ([str(gem)] if gem else []):
            raise ValueError(head["encoded_item"])
        stats = head["gildra_applied_stats_v1"]
        sample = p["collected_data"]["dps"]
        if (
            sample["count"] != n - 1
            or not sample["mean"] > 0
            or not sample["mean_std_dev"] > 0
        ):
            raise ValueError("incomplete DPS")
        return {
            "mean": sample["mean"],
            "error": sample["mean_std_dev"],
            "stats": {i: v for i, v in enumerate(stats) if v},
            "warnings": result.stderr.decode().splitlines(),
        }


def main(source, binary, out):
    inputs = {
        key: (source / "profiles" / key.split("_")[0] / (key + ".simc")).read_text()
        for key in PROFILES
    }

    # The stock MID1 talent exports reference nodes removed in 18428cd.
    # Preserve the gear and use the same validated tree as the MID2 profile.
    for spec in ("Warrior_Fury", "Mage_Fire"):
        line = re.search(r"^talents=.*$", inputs["MID2_" + spec], re.M)[0]
        inputs["MID1_" + spec] = re.sub(
            r"^talents=.*$", line, inputs["MID1_" + spec], flags=re.M
        )

    # Stock MID1 Fury equips a diamond without an actual socket.
    inputs["MID1_Warrior_Fury"] = inputs["MID1_Warrior_Fury"].replace(
        "id=249952,bonus_id=12806/13335,", "id=249952,bonus_id=12806/13335/13668,"
    )
    out.mkdir(exist_ok=True)

    def run(job):
        key, n, gem = job
        path = out / f"{key}.{n}.{gem}.json"
        identity = {
            "sha256": hashlib.sha256(inputs[key].encode()).hexdigest(),
            "gem": gem,
            "iterations": n,
            "seed": RUNS[n],
            "profile": key,
        }
        if path.exists():
            if json.loads(path.read_text())["identity"] != identity:
                raise ValueError("stale profile")
            return
        measurement = measure(binary.resolve(), inputs[key], gem, n)
        path.write_text(json.dumps({"identity": identity, **measurement}))
        print(key, n, gem, measurement["mean"], flush=True)

    jobs = [(key, n, gem) for n in RUNS for key in PROFILES for gem in GEMS]
    with ThreadPoolExecutor(max_workers=5) as pool:
        list(pool.map(run, jobs))


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
