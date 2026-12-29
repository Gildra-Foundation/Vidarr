"""Run in standalone/retail-market. No network, external scorer or prior results."""

import csv
import json
from hashlib import sha256
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path("../retail-formulas").resolve()))
from measure_hybrid_scaling import measure

FIX = Path("../../apps/web/tests/auction/completion/fixtures").resolve()
PROFILE = Path("../fury-poc/hero.simc").resolve()
DATA = Path("data").resolve()
JOBS = [
    f"{capture}/{row['id']}/12500000"
    for capture in sorted(json.loads(Path("captures.json").read_text()))
    for row in json.loads((FIX / capture / "manifest.json").read_text())["files"]
    if row["id"]
]
SINGLE = [5]
BATCH = [5, 13, 4, 10]
CONTROLS = [4, 8, 10, 12]


def runs(switch=False):
    if switch:
        # Follow up on the one change from the first predicted purchase.
        yield "plate", [9], 8, 1, 56113, 4096
        yield "control", [9], 8, 1, 998731, 4096
        return
    yield "plate", list(range(len(JOBS))), 8, 2, 56113, 4096
    configs = [(SINGLE, threads, 1) for threads in [1, 4, 8]] + [
        (BATCH, 8, n) for n in [1, 2, 4]
    ]
    for i in range(3):
        for jobs, threads, n in configs[i * 2 :] + configs[: i * 2]:
            yield "plate", jobs, threads, n, 56113, 4096
    for i in CONTROLS:
        yield "plate", [i], 8, 1, 56113, 4096
        yield "control", [i], 8, 1, 998731, 4096


def benchmark(exe, out, switch=False):
    out.mkdir()
    with (out / "time.csv").open("x") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            "run mode jobs workers resident seed groups wall_s user_s sys_s rss_kib".split()
        )
        for run, (mode, ids, w, n, seed, groups) in enumerate(runs(switch)):
            with tempfile.TemporaryDirectory() as root:
                folder = Path(root) / "result"
                _, timing = measure(
                    [
                        str(exe),
                        mode,
                        str(DATA),
                        str(FIX),
                        str(PROFILE),
                        str(w),
                        str(n),
                        str(seed),
                        str(groups),
                        str(folder),
                        *[JOBS[x] for x in ids],
                    ]
                )
                meta = json.loads((folder / "complete.json").read_text())
                if len(meta["jobs"]) != len(ids) or meta["complete_market"]:
                    raise ValueError("invalid batch")
                hashes = []
                for i, key in enumerate(ids):
                    d = folder / str(i)
                    result = {
                        f.stem: json.loads(f.read_text())
                        for f in sorted(d.glob("*.json"))
                    }
                    result["summary"] = meta["jobs"][i]
                    raw = (
                        json.dumps(
                            result,
                            sort_keys=True,
                            separators=(",", ":"),
                            allow_nan=False,
                        )
                        + "\n"
                    ).encode()
                    path = out / f"{mode}-{key}.json"
                    if path.exists():
                        if path.read_bytes() != raw:
                            raise ValueError(f"non-deterministic ranking {run} {key}")
                    else:
                        path.write_bytes(raw)
                    hashes.append(sha256(raw).hexdigest())
                writer.writerow(
                    [
                        run,
                        mode,
                        "+".join(map(str, ids)),
                        w,
                        n,
                        seed,
                        groups,
                        *timing.values(),
                    ]
                )
                stream.flush()
                (out / f"{run}.sha256").write_text(
                    "".join(
                        f"{h}  {mode}-{i}.json\n"
                        for h, i in zip(hashes, ids, strict=True)
                    )
                )
    paths = [out / f"{i}.sha256" for i, _ in enumerate(runs(switch))]
    (out / "runs.sha256").write_text("".join(p.read_text() for p in paths))
    for p in paths:
        p.unlink()


if __name__ == "__main__":
    benchmark(
        Path(sys.argv[1]).resolve(), Path(sys.argv[2]), sys.argv[3:] == ["--switch"]
    )
