"""One complete replay at 160 MiB and three runs per selected world."""

from contextlib import redirect_stdout
import csv
from hashlib import sha256
import json
from statistics import median
import tempfile
from replay import Path, sys, cases, r, HERE


def schedule(i):
    yield "plate", range(14), 3
    for _ in range(3):
        yield "plate", [i], 3
    yield "control", [i], 3


def run(exe):
    for name, case, _ in cases():
        i = case.CONTROLS[0]
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work) / name
            with redirect_stdout(sys.stderr):
                r.record(
                    exe,
                    folder,
                    profiles=case.PROFILES,
                    seeds=case.SEEDS,
                    series=lambda: schedule(i),
                    memory_mib=160,
                )
            with (folder / "time.csv").open() as stream:
                times = list(csv.DictReader(stream))
            costs = (folder / "resources.jsonl").read_text().splitlines()
            for t, raw in zip(times, costs, strict=True):
                key = t["jobs"]
                output = json.loads((folder / f"{t['mode']}-{key}.json").read_bytes())
                print(
                    r.encode(
                        dict(
                            name=name,
                            time=t,
                            raw=json.loads(raw),
                            rows=(
                                output
                                if t["mode"] == "plate" and key == str(i)
                                else None
                            ),
                        )
                    ),
                    flush=True,
                )


def check(src):
    with src.open() as stream:
        samples = [json.loads(line) for line in stream]
    if len(samples) != 10:
        raise ValueError("count")
    for pos, (name, case, _) in enumerate(cases()):
        group = samples[pos * 5 : pos * 5 + 5]
        i = case.CONTROLS[0]
        primary = HERE / "runs" / name
        control = HERE / "runs" / (name + "-control")
        batch = json.loads(next(primary.glob("plate-0+*.json")).read_bytes())
        full = json.loads((control / f"control-{i}.json").read_bytes())
        times = []
        for j, (s, (mode, ids, n)) in enumerate(zip(group, schedule(i), strict=True)):
            t, raw = s["time"], s["raw"]
            key = "+".join(map(str, ids))
            if (
                s["name"],
                t["mode"],
                t["jobs"],
                int(t["resident"]),
                int(t["run"]),
                raw["run"],
            ) != (name, mode, key, n, j, j):
                raise ValueError("schedule")
            rows = (
                full
                if mode == "control"
                else (batch if j == 0 else batch[3 * i : 3 * i + 3])
            )
            if s["rows"] != (rows if 0 < j < 4 else None):
                raise ValueError("single")
            digest = sha256((r.encode(rows) + "\n").encode()).hexdigest()
            if t["digest"] != digest or raw["complete"]["jobs"] != [
                a["summary"] for a in rows
            ]:
                raise ValueError("changes")
            if raw["resources"]["limit_bytes"] != 160 * 2**20:
                raise ValueError("memory")
            times.append(
                [
                    float(t["wall_s"]),
                    float(t["user_s"]) + float(t["sys_s"]),
                    int(t["rss_kib"]) / 1024,
                ]
            )
        for kind, subset in [
            ("batch", times[:1]),
            ("short", times[1:4]),
            ("control", times[4:]),
        ]:
            wall, cpu, rss = zip(*subset)
            print(
                name,
                kind,
                len(wall),
                f"wall {median(wall):.3f} [{min(wall):.3f},{max(wall):.3f}] CPU {median(cpu):.3f} max_MiB {max(rss):.3f}",
            )
        print("speedup", round(times[4][0] / median(t[0] for t in times[1:4]), 3))


if __name__ == "__main__":
    if len(sys.argv) == 2:
        run(Path(sys.argv[1]).resolve())
    elif len(sys.argv) == 3 and sys.argv[1] == "--check":
        check(Path(sys.argv[2]))
    elif len(sys.argv) == 1:
        check(HERE / "clock.jsonl")
    else:
        raise SystemExit("Pass CLI path or --check FILE")
