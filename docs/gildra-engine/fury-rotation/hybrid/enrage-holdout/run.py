"""From standalone/retail-market, freeze both complete orders before any control."""

from hashlib import sha256
from pathlib import Path
import csv
import json
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PROFILES = HERE.parent / "independent-market/inputs"
FIX = Path("../../apps/web/tests/auction/completion/fixtures").resolve()
DATA = Path("data").resolve()
sys.path.insert(0, str(Path("../retail-formulas").resolve()))
from measure_hybrid_scaling import measure

BUDGET = 8_000_000
SEEDS = {"eu": 2912066017, "us": 2912066018}
METHODS = ("fixed", "chain")


def need(test, message):
    if not test:
        raise ValueError(message)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def cases():
    profiles = list(csv.DictReader((PROFILES / "cases.csv").read_text().splitlines()))
    for region, race in [("eu", "human"), ("us", "dwarf")]:
        # Only physical row counts and pinned input identities enter selection.
        rows, snapshot, realm = min(
            (v["rows"], p.parent.name, v["id"])
            for p in FIX.glob(f"{region}-*/manifest.json")
            for v in json.loads(p.read_bytes())["files"]
            if v["id"] not in (None, 1151, 3693, 1925)
        )
        for level in ("81", "90"):
            (p,) = [p for p in profiles if (p["race"], p["level"]) == (race, level)]
            need(digest(PROFILES / p["profile"]) == p["sha256"], p["profile"])
            yield f"{snapshot}/{realm}/{BUDGET}", p["profile"], rows


def manifest():
    return "".join(f"{job}\t{name}\t{rows}\n" for job, name, rows in cases())


def freeze(exe, out):
    out.mkdir()
    (out / "cases.tsv").write_text(manifest())
    with tempfile.TemporaryDirectory() as work:
        jobs = Path(work) / "manifest.tsv"
        jobs.write_text(
            "".join(f"{job}\t{PROFILES / name}\n" for job, name, _ in cases())
        )
        record = {"binary": digest(exe), "cases": digest(out / "cases.tsv")}
        for method in METHODS:
            raw, cost = measure(
                [str(exe), str(DATA), str(FIX), str(jobs), method, "8", "1"]
            )
            data, ns = raw.rstrip(b"\n").rsplit(b"\n", 1)
            path = out / f"{method}.jsonl"
            path.write_bytes(data + b"\n")
            rows = list(map(json.loads, data.splitlines()))
            sizes = [len(v["carts"]) for v in rows]
            need(len(rows) == 4 and min(sizes) > 6, sizes)
            record[method] = dict(digest=digest(path), priority_ns=int(ns), **cost)
            print(method, sizes, sum(sizes), record[method], flush=True)
        (out / "frozen.json").write_text(json.dumps(record, indent=2) + "\n")


def frozen(out):
    data = json.loads((out / "frozen.json").read_bytes())
    need((out / "cases.tsv").read_text() == manifest(), "cases")
    need(digest(out / "cases.tsv") == data["cases"], "case digest")
    for mode in METHODS:
        need(digest(out / f"{mode}.jsonl") == data[mode]["digest"], mode)
    return digest(out / "frozen.json")


def control(exe, out):
    lock = frozen(out)
    with (out / "control.csv").open("x") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            "region seed groups frozen binary digest wall_s user_s sys_s rss_kib".split()
        )
        for region, groups in [("eu", 192), ("us", 384)]:
            (job, first, _), (other, second, _) = [
                v for v in cases() if v[0].startswith(region + "-")
            ]
            need(job == other and frozen(out) == lock, region)
            seed = SEEDS[region]
            with tempfile.TemporaryDirectory() as work:
                root = Path(work) / "control"
                _, cost = measure(
                    [
                        str(exe),
                        "control",
                        str(DATA),
                        str(FIX),
                        str(PROFILES / first),
                        "8",
                        "2",
                        str(seed),
                        str(groups),
                        str(root),
                        "--memory-mib",
                        "192",
                        "--also",
                        str(PROFILES / second),
                        job,
                    ]
                )

                def bundle(folder):
                    return {
                        p.stem: json.loads(p.read_bytes())
                        for p in folder.glob("*.json")
                    }

                result = bundle(root)
                result["actors"] = [bundle(root / str(i)) for i in [0, 1]]
                path = out / f"control-{region}.json"
                path.write_text(
                    json.dumps(
                        result, sort_keys=True, separators=(",", ":"), allow_nan=False
                    )
                    + "\n"
                )
                row = [
                    region,
                    seed,
                    groups,
                    lock,
                    digest(exe),
                    digest(path),
                    *cost.values(),
                ]
                writer.writerow(row)
                stream.flush()
                print(*row, flush=True)


if __name__ == "__main__":
    action = {"freeze": freeze, "control": control}[sys.argv[1]]
    action(Path(sys.argv[2]).resolve(), Path(sys.argv[3]))
