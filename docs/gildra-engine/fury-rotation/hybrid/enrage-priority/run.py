"""Record all orders before opening any full-score controls."""

from pathlib import Path
import csv
from hashlib import sha256
import sys
import tempfile

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
INPUT = BASE / "independent-market/inputs"
sys.path.insert(0, str(Path("../retail-formulas").resolve()))
from measure_hybrid_scaling import measure


def table(path):
    return list(csv.DictReader(path.read_text().splitlines()))


def cases():
    cases = table(INPUT / "cases.csv")
    fixed = [("us-20261225-0018/1151/12500000", r["profile"]) for r in cases]
    extra = [
        (r["job"], r["profile"]) for r in table(BASE / "precision-holdout/cases.csv")
    ]
    for r in cases:
        if sha256((INPUT / r["profile"]).read_bytes()).hexdigest() != r["sha256"]:
            raise ValueError(r["profile"])
    if len(fixed) != 16 or len(extra) != 4 or len(set(fixed + extra)) != 20:
        raise ValueError("case list")
    return fixed + extra


def record(exe, out, passes):
    out.mkdir()
    with tempfile.TemporaryDirectory() as work, (out / "time.csv").open("x") as stream:
        manifest = Path(work) / "cases.tsv"
        manifest.write_text("".join(f"{job}\t{INPUT/name}\n" for job, name in cases()))
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            "trial method workers passes priority_ns wall_s user_s sys_s rss_kib digest".split()
        )
        for i in range(3):
            for j in range(2):
                for k in range(2):
                    workers = (1, 8)[(i + j) % 2]
                    mode = ("fixed", "chain")[(i + j + k) % 2]
                    raw, cost = measure(
                        [
                            str(exe),
                            str(Path("data").resolve()),
                            str(
                                Path(
                                    "../../apps/web/tests/auction/completion/fixtures"
                                ).resolve()
                            ),
                            str(manifest),
                            mode,
                            str(workers),
                            str(passes),
                        ]
                    )
                    scores, ns = raw.rstrip(b"\n").rsplit(b"\n", 1)
                    scores += b"\n"
                    path = out / f"{mode}.jsonl"
                    if path.exists():
                        if path.read_bytes() != scores:
                            raise ValueError((mode, workers))
                    else:
                        path.write_bytes(scores)
                    row = [
                        i,
                        mode,
                        workers,
                        passes,
                        int(ns),
                        *cost.values(),
                        sha256(scores).hexdigest(),
                    ]
                    writer.writerow(row)
                    stream.flush()
                    print(*row, flush=True)


if __name__ == "__main__":
    record(Path(sys.argv[1]).resolve(), Path(sys.argv[2]), int(sys.argv[3]))
