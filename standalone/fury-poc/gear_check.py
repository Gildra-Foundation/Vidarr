"""Fresh independent samples for the 24 prepared loadouts."""

from functools import partial
import json
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from offline import BUILD, arguments, load, resolve
from trials import cases, opts


def measure(pair, *, cache, sim, rust, fights=2500):
    i, (name, data) = pair
    args = arguments(resolve(cache, data))
    rust_seed, sim_seed = 1455010 + i, 755010 + i
    line = (
        subprocess.check_output(
            [rust, str(10 * fights), str(rust_seed), *args], text=True
        )
        .splitlines()[-1]
        .split()
    )
    if line[0] != "DPS" or line[2] != "CI95":
        raise ValueError(line)
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "gear.simc"
        path.write_text(data)
        out = path.with_suffix(".json")
        subprocess.run(
            [
                sim,
                str(path),
                *opts,
                f"iterations={fights + 1}",
                f"seed={sim_seed}",
                f"json={out},version=2",
            ],
            check=True,
            capture_output=True,
        )
        report = json.loads(out.read_text())
    player = report["sim"]["players"][0]
    ref = player["collected_data"]["dps"]
    if report["git_revision"] != BUILD or ref["count"] != fights:
        raise ValueError(name)
    if any(a["name"] == "slayers_strike" for a in player["stats"]) != (
        args[0] == "slayer"
    ):
        raise ValueError(name)
    print(name, line[1], ref["mean"], flush=True)
    return name, dict(
        rust=float(line[1]),
        rust_se=float(line[3]) / 1.96,
        rust_seed=rust_seed,
        simc=ref["mean"],
        simc_se=ref["mean_std_dev"],
        simc_seed=sim_seed,
    )


if __name__ == "__main__":
    sim, rust = sys.argv[1:]
    cache = load()
    candidates = [
        (k, d) for k, d in cases() if k.startswith(("Elkardia-", "MID1-", "MID2-"))
    ]
    run = partial(measure, cache=cache, sim=sim, rust=rust)
    with ThreadPoolExecutor(6) as pool:
        results = dict(pool.map(run, enumerate(candidates)))
    Path("gear_samples.json").write_text(json.dumps(results, indent=2) + "\n")
