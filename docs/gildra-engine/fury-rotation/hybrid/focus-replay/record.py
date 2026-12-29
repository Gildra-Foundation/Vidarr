"""Paired cold calls on the original raw inputs and disjoint final group streams."""

import csv
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile

BASE = Path(__file__).resolve().parent.parent
PROFILES = BASE / "independent-market/inputs"
FIX = Path("../../apps/web/tests/auction/completion/fixtures").resolve()
sys.path.insert(0, str(Path("../retail-formulas").resolve()))
from measure_hybrid_scaling import measure


def cases():
    standard = list(csv.DictReader((PROFILES / "cases.csv").read_text().splitlines()))
    for v in standard:
        if sha256((PROFILES / v["profile"]).read_bytes()).hexdigest() != v["sha256"]:
            raise ValueError(v["profile"])
    yield "us-20261225-0018/1151/12500000", [
        v["profile"] for v in standard
    ], 12039141, 512
    old = list(
        csv.DictReader((BASE / "precision-holdout/cases.csv").read_text().splitlines())
    )
    for region in ("eu", "us"):
        a, b = [r for r in old if r["region"] == region]
        if a["job"] != b["job"]:
            raise ValueError(region)
        yield a["job"], [a["profile"], b["profile"]], 66615331, 512
    extra = [
        s.split("\t")
        for s in (BASE / "enrage-holdout/runs/cases.tsv").read_text().splitlines()
    ]
    for region, seed, n in [("eu", 2912256017, 192), ("us", 2912256018, 384)]:
        a, b = [r for r in extra if r[0].startswith(region + "-")]
        if a[0] != b[0]:
            raise ValueError(region)
        yield a[0], [a[1], b[1]], seed, n


def collect(exe, job, names, seed, n, depth, focus, workers=8):
    with tempfile.TemporaryDirectory() as work:
        root = Path(work) / "out"
        cmd = [
            str(exe),
            "plate",
            str(Path("data").resolve()),
            str(FIX),
            str(PROFILES / names[0]),
            str(workers),
            "3" if len(names) > 2 else "2",
            str(seed),
            str(n),
            str(root),
            "--memory-mib",
            "192",
            "--final-groups",
            str(depth),
            "--priority",
            "enrage",
        ]
        if len(names) > 2:
            cmd += ["--exclude-omnium"]
        if focus:
            cmd += ["--focus-final"]
        for name in names[1:]:
            cmd += ["--also", str(PROFILES / name)]
        _, cost = measure([*cmd, job])

        def bundle(path):
            return {f.stem: json.loads(f.read_bytes()) for f in path.glob("*.json")}

        obj = bundle(root)
        obj["actors"] = [bundle(root / str(i)) for i in range(len(names))]
        blob = (
            json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)
            + "\n"
        ).encode()
        return blob, cost


def run(exe, out):
    out.mkdir()
    with (out / "time.csv").open("x") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            "trial method realm profiles groups seed digest wall_s user_s sys_s rss_kib".split()
        )
        for trial in range(3):
            for i, (job, names, seed, n) in enumerate(cases()):
                realm = job.split("/")[1]
                for mode in (
                    ["full", "focus"] if (trial + i) % 2 == 0 else ["focus", "full"]
                ):
                    blob, cost = collect(
                        exe, job, names, seed, n, 8192, mode == "focus"
                    )
                    file = out / f"{mode}-{realm}.json"
                    if file.exists():
                        if blob != file.read_bytes():
                            raise ValueError(file)
                    else:
                        file.write_bytes(blob)
                    row = [
                        trial,
                        mode,
                        realm,
                        len(names),
                        n,
                        seed,
                        sha256(blob).hexdigest(),
                        *cost.values(),
                    ]
                    writer.writerow(row)
                    stream.flush()
                    print(*row, flush=True)


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
