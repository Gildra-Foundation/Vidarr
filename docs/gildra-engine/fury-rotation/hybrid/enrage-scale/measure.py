"""One binary. Plate repeats bracket the full-depth control. No external scoring."""

from pathlib import Path
import csv
import json
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "enrage-holdout"))
import run as dataset


def run(exe, out):
    out.mkdir()
    with (out / "time.csv").open("x") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            "trial method region groups seed digest wall_s user_s sys_s rss_kib".split()
        )
        for trial, model in enumerate(
            ["fixed", "enrage", "control", "enrage", "fixed", "fixed", "enrage"]
        ):
            for region, groups in [("eu", 192), ("us", 384)]:
                (job, a, _), (other, b, _) = [
                    v for v in dataset.cases() if v[0].startswith(region + "-")
                ]
                dataset.need(job == other, region)
                full = model == "control"
                seed = dataset.SEEDS[region] if full else dataset.SEEDS[region] + 190000
                with tempfile.TemporaryDirectory() as work:
                    root = Path(work) / "out"
                    args = [
                        str(exe),
                        "control" if full else "plate",
                        str(dataset.DATA),
                        str(dataset.FIX),
                        str(dataset.PROFILES / a),
                        "8",
                        "2",
                        str(seed),
                        str(groups),
                        str(root),
                        "--memory-mib",
                        "192",
                        "--also",
                        str(dataset.PROFILES / b),
                    ]
                    if not full:
                        args += ["--priority", model, "--final-groups", "8192"]
                    _, cost = dataset.measure([*args, job])

                    def bundle(path):
                        return {
                            f.stem: json.loads(f.read_bytes())
                            for f in path.glob("*.json")
                        }

                    data = bundle(root)
                    data["actors"] = [bundle(root / str(i)) for i in [0, 1]]
                    blob = (
                        json.dumps(
                            data, sort_keys=True, separators=(",", ":"), allow_nan=False
                        )
                        + "\n"
                    ).encode()
                    path = out / f"{model}-{region}.json"
                    if path.exists():
                        dataset.need(blob == path.read_bytes(), path)
                    else:
                        path.write_bytes(blob)
                    row = [
                        trial,
                        model,
                        region,
                        groups,
                        seed,
                        dataset.digest(path),
                        *cost.values(),
                    ]
                    writer.writerow(row)
                    stream.flush()
                    print(*row, flush=True)


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
