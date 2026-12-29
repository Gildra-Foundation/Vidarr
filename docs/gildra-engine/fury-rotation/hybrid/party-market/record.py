"""Fresh retail-market processes, with the frozen predictions committed to disk first."""

import csv
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "cold"))
from measure import PROFILE, DATA, FIX, JOBS, measure

PROFILES = [PROFILE, *(PROFILE.parent / "inputs" / f"MID{i}.simc" for i in [1, 2])]
CONTROLS = (8, 10, 4)
SEEDS = {"plate": 634577, "control": 7458831}
GROUPS = 4096


def schedule():
    yield "plate", range(14), 3
    for i in CONTROLS:
        yield "plate", [i], 3
    for i in CONTROLS:
        yield "control", [i], 3
    for r in range(3):
        for active in ([1, 3] if r % 2 == 0 else [3, 1]):
            yield "plate", [5], active


def encode(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)


def record(
    exe, output, *, profiles=PROFILES, series=schedule, seeds=SEEDS, memory_mib=None
):
    output.mkdir()
    with (output / "time.csv").open("x") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            "run mode jobs resident wall_s user_s sys_s rss_kib digest".split()
        )
        for run, (mode, jobs, active) in enumerate(series()):
            ids = "+".join(map(str, jobs))
            print(run, mode, ids, active, flush=True)
            with tempfile.TemporaryDirectory() as root:
                folder = Path(root) / "results"
                _, cost = measure(
                    [
                        str(exe),
                        mode,
                        str(DATA),
                        str(FIX),
                        str(profiles[0]),
                        "8",
                        str(active),
                        str(seeds[mode]),
                        str(GROUPS),
                        str(folder),
                        "--exclude-omnium",
                        *(
                            arg
                            for profile in profiles[1:]
                            for arg in ("--also", str(profile))
                        ),
                        *(
                            ["--memory-mib", str(memory_mib)]
                            if memory_mib is not None
                            else []
                        ),
                        *[JOBS[i] for i in jobs],
                    ]
                )
                complete = json.loads((folder / "complete.json").read_text())
                resources = json.loads((folder / "resources.json").read_text())
                rows = []
                for i, summary in enumerate(complete["jobs"]):
                    row = {
                        p.stem: json.loads(p.read_bytes())
                        for p in (folder / str(i)).glob("*.json")
                    }
                    row["summary"] = summary
                    rows.append(row)
                content = encode(rows) + "\n"
                dest = output / f"{mode}-{ids}.json"
                if dest.exists():
                    if dest.read_text() != content:
                        raise ValueError(f"nondeterministic job {run}")
                else:
                    dest.write_text(content)
                with (output / "resources.jsonl").open("a") as out:
                    print(
                        encode(
                            {"run": run, "complete": complete, "resources": resources}
                        ),
                        file=out,
                    )
                writer.writerow(
                    [
                        run,
                        mode,
                        ids,
                        active,
                        *cost.values(),
                        sha256(content.encode()).hexdigest(),
                    ]
                )
                stream.flush()


if __name__ == "__main__":
    record(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
