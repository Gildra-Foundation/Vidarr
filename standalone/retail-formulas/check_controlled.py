"""Compare the standalone two-action expectation against fresh SimC fights."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile


def main(sim):
    reference = subprocess.check_output(
        [sim, "spell_query=spell.id=383852@90"], text=True
    )
    if "18428cd" not in reference or "12.1.0.69587 Live" not in reference:
        raise ValueError("Wrong SimC build")
    result = subprocess.check_output(
        ["cargo", "run", "--offline", "--quiet", "--example", "controlled"], text=True
    )
    print("seconds,seed,count,bt,rb,rust_dps,simc_dps,simc_se,error_percent")
    failed = False
    for line in result.splitlines():
        seconds, bt, rb, dps = line.split()
        seed = 53400 + int(seconds)
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "result.json"
            subprocess.run(
                [
                    sim,
                    "tests/controlled.simc",
                    f"max_time={seconds}",
                    f"seed={seed}",
                    "iterations=10001",
                    f"json2={path}",
                ],
                stdout=subprocess.DEVNULL,
                check=True,
            )
            player = json.loads(path.read_text())["sim"]["players"][0]
        casts = {s["name"]: s["num_executes"]["mean"] for s in player["stats"]}
        d = player["collected_data"]["dps"]
        error = 100 * (float(dps) / d["mean"] - 1)
        print(
            f'{seconds},{seed},{d["count"]},{bt},{rb},{dps},{d["mean"]:.6f},{d["mean_std_dev"]:.6f},{error:+.4f}',
            flush=True,
        )
        failed |= (
            abs(error) > 0.5
            or d["count"] != 10000
            or abs(casts["bloodthirst"] - int(bt)) > 0.001
            or abs(casts["raging_blow"] - int(rb)) > 0.001
        )
    if failed or len(result.splitlines()) != 3:
        raise SystemExit("Check DPS, sample count and cast counts")


if __name__ == "__main__":
    main(sys.argv[1])
