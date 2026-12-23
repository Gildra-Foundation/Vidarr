"""Fix the gear of the two endgame profiles and substitute only the talent string."""

import sys, json, subprocess, re, tempfile
from pathlib import Path
from trials import opts, hero, replace
from concurrent.futures import ThreadPoolExecutor

sim, rust = sys.argv[1:]


def run(name):
    data = replace(
        Path("inputs/" + name + ".simc").read_text(),
        "talents",
        re.search("talents=(.*)", hero)[1],
    )
    with tempfile.TemporaryDirectory() as d:
        t = Path(d)
        f = t / "in.simc"
        f.write_text(data)
        r = subprocess.run(
            [
                sim,
                str(f),
                *opts,
                "iterations=1501",
                "seed=9931",
                "json=" + str(t / "report") + ",version=2",
            ],
            capture_output=True,
            text=True,
        )
        if r.returncode:
            raise ValueError(r.stderr)
        p = json.loads((t / "report").read_text())["sim"]["players"][0]
        assert "slayers_strike" not in [a["name"] for a in p["stats"]]
        s = p["collected_data"]["buffed_stats"]["stats"]
        v = [
            s["attack_power"],
            s["haste_pct"],
            s["crit_pct"],
            s["versatility_pct"],
            s["mastery_pct"],
            3430 / 4900,
        ]
        for slot in ("main_hand", "off_hand"):
            w = p["gear"][slot]["gildra_weapon"]
            v.extend(
                [w["dps"], w["speedSeconds"], (w["minDamage"] + w["maxDamage"]) / 2]
            )
        line = (
            subprocess.check_output([rust, "10000", "19931", *map(str, v)], text=True)
            .splitlines()[-1]
            .split()
        )
        ref = p["collected_data"]["dps"]
        return name, dict(
            simc=ref["mean"],
            rust=float(line[1]),
            error_pct=100 * (float(line[1]) / ref["mean"] - 1),
            stats=v,
        )


with ThreadPoolExecutor(2) as pool:
    Path("controls.json").write_text(
        json.dumps(dict(pool.map(run, ["MID1", "MID2"])), indent=2) + "\n"
    )
