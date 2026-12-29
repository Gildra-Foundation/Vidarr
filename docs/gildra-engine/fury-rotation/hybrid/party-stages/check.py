"""Check grants and reconstruct lower bounds on elapsed time per stage."""

import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / "party-reuse"


def require(ok, label):
    if not ok:
        raise ValueError(label)


def check(root):
    data = json.loads((root / "run.json").read_text())
    reference = json.loads((OLD / "runs.jsonl").read_text().splitlines()[1])
    require(data["limit"] == 160 and data["digest"] == reference["digest"], "rankings")
    for key in ["complete", "resources"]:
        require(data[key] == reference[key], key)
    r = data["resources"]
    expected = {
        "frozen": list(enumerate(r["workers"])),
        "checked": [(i, b["workers"]) for i, b in enumerate(r["verification_batches"])],
        "refined": [(i, v) for i, v in enumerate(r["refinement_workers"]) if v],
    }
    durations = {}
    stages = []
    for line in (root / "timing.txt").read_text().splitlines():
        m = re.fullmatch(
            r"(job|batch) (\d+) (frozen|checked|refined) workers (\d+) elapsed_ms (\d+\.\d+)",
            line,
        )
        require(m, line)
        unit, index, stage, workers, ms = m.groups()
        require((stage == "checked") == (unit == "batch"), line)
        key = stage, int(index), int(workers)
        require(key not in durations and float(ms) > 0, line)
        durations[key] = float(ms) / 1000
        stages.append(stage)
    require(stages == [k for k, v in expected.items() for _ in v], "order")
    total = 0.0
    for stage, grants in expected.items():
        seconds = 0.0
        wave = 0.0
        used = 0
        for i, share in grants:
            wave = max(wave, durations[stage, i, share])
            used += share
            require(used <= 8, "oversubscribed")
            if used == 8:
                seconds += wave
                used = 0
                wave = 0.0
        require(used == 0, "missing worker")
        print(stage, len(grants), f"wave_maxima_s {seconds:.6f}")
        total += seconds
    t = data["timing"]
    wall = float(t["wall_s"])
    cpu = float(t["user_s"]) + float(t["sys_s"])
    require(wall >= total and cpu > 0 and t["max_rss_kib"] > 0, "timing")
    print(
        f"wall_s {wall:.6f} outside_s {wall-total:.6f} CPU_s {cpu:.6f} peak_MiB {t['max_rss_kib']/1024:.3f}"
    )


if __name__ == "__main__":
    check(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE)
