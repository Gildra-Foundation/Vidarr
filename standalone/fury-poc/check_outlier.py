"""Fresh reference seeds for the largest observed delta error, independent of selection."""

import sys, json, math, subprocess, tempfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from trials import cases, opts


def simulate(i):
    key = ["Human90-base", "Human90-voodoo"][i % 2]
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "hero.simc"
        path.write_text(dict(cases())[key])
        out = path.with_suffix(".json")
        subprocess.run(
            [
                sys.argv[1],
                str(path),
                *opts,
                "iterations=4001",
                "seed=" + str(60060 + i),
                "json=" + str(out) + ",version=2",
            ],
            capture_output=True,
            check=True,
        )
        p = json.loads(out.read_text())["sim"]["players"][0]
        dps = p["collected_data"]["dps"]
        assert dps["count"] == 4000
        return [dps["mean"], dps["mean_std_dev"]]


with ThreadPoolExecutor(6) as pool:
    values = list(pool.map(simulate, range(6)))
delta = sum(v[0] * (-1 if i % 2 == 0 else 1) for i, v in enumerate(values)) / 3
ci = 1.96 * math.sqrt(sum(v[1] ** 2 for v in values)) / 3
print(delta, ci)
Path("outlier.json").write_text(
    json.dumps(dict(runs=values, delta=delta, ci=ci), indent=2) + "\n"
)
