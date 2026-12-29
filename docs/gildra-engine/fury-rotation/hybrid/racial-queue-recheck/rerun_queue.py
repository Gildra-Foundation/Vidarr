"""Use the original inputs and compare four equal-seed output files to the archive."""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / "racial-queue"
sys.path.insert(0, str(OLD))
import market

# Measure only once per distinct seed at eight workers.
ORDER = tuple((label, 8) for label in market.TRIALS)
encode = market.runner.encode


def baseline(label):
    return json.loads((OLD / "runs" / f"{label}.json").read_bytes())


def delta(folder):
    changes = {}
    for label, _ in ORDER:
        before = baseline(label)
        after = json.loads((folder / f"{label}.json").read_bytes())
        for i, (old, new) in enumerate(zip(before, after, strict=True)):
            if new == old:
                continue
            if any(new[key] != old[key] for key in ("actor", "audit", "frozen")):
                raise ValueError(f"{label} inputs or shortlist changed")
            changes.setdefault(label, {})[str(i)] = {
                key: v for key, v in new.items() if old.get(key) != v
            }
    return changes


def restore(root, folder):
    changes = json.loads((root / "changes.json").read_bytes())
    for label, _ in ORDER:
        rows = baseline(label)
        for i, update in changes.get(label, {}).items():
            rows[int(i)].update(update)
        (folder / f"{label}.json").write_text(encode(rows) + "\n")
    (folder / "runs.jsonl").write_bytes((root / "runs.jsonl").read_bytes())
    if delta(folder) != changes:
        raise ValueError("unexpected delta")


def measure(binary, out):
    with TemporaryDirectory() as work:
        root = Path(work) / "runs"
        market.collect(binary, root, schedule=ORDER)
        (out / "changes.json").write_text(encode(delta(root)) + "\n")
        (out / "runs.jsonl").write_bytes((root / "runs.jsonl").read_bytes())


if __name__ == "__main__":
    measure(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
