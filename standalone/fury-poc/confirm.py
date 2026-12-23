"""Fresh seeds for finalists only. Results stand alone, not pooled with selection."""

from trials import cases, opts
from pathlib import Path
import tempfile, subprocess, sys, json, concurrent.futures as cf

sim, rust = sys.argv[1:]
stats = json.loads(Path("inputs/stats.json").read_text())


def run(pair):
    i, (name, data) = pair
    if name.split("-")[0].startswith("MID") or name.split("-")[1] not in (
        "light_whirl",
        "voodoo_spine",
        "whirl",
    ):
        return
    with tempfile.TemporaryDirectory() as d:
        t = Path(d)
        f = t / "in.simc"
        f.write_text(data)
        subprocess.run(
            [
                sim,
                str(f),
                *opts,
                "iterations=8001",
                "seed=" + str(782011 + i),
                "json=" + str(t / "report") + ",version=2",
            ],
            capture_output=True,
            check=True,
        )
        ref = json.loads((t / "report").read_text())["sim"]["players"][0][
            "collected_data"
        ]["dps"]
        assert ref["count"] == 8000
        line = (
            subprocess.check_output(
                [rust, "100000", str(863216 + i), *map(str, stats[name])], text=True
            )
            .splitlines()[-1]
            .split()
        )
        row = [ref["mean"], ref["mean_std_dev"], float(line[1]), float(line[3]) / 1.96]
        print(name, row, flush=True)
        return name, row


with cf.ThreadPoolExecutor(4) as pool:
    Path("confirmation.json").write_text(
        json.dumps(dict(x for x in pool.map(run, enumerate(cases())) if x), indent=2)
        + "\n"
    )
