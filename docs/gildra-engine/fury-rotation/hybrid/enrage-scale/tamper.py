"""Try inconsistent edits including new matching file hashes, without rerunning Rust."""

import csv
from hashlib import sha256
import json
from pathlib import Path
import tempfile
from verify import verify, v

data = Path(__file__).resolve().parent / "runs"
changes = [
    ("time", "time", ["wall_s"], "nan"),
    ("region", "time", ["region"], "us"),
    ("seed", "time", ["seed"], "2912066017"),
    ("incomplete", "enrage", ["complete", "complete_market"], True),
    ("unresolved", "enrage", ["complete", "jobs", 0, "unresolved"], False),
    ("priority", "enrage", ["actors", 0, "frozen", "priority_model"], "fixed"),
    ("price", "enrage", ["actors", 0, "frozen", "predictions", 0, "price"], 1),
    ("gain", "fixed", ["actors", 0, "checked", "ranking", 1, "gain_pct"], 999),
    (
        "reference",
        "fixed",
        ["actors", 0, "checked", "ranking", 1, "vs_leader", "index"],
        999,
    ),
    ("sample", "enrage", ["actors", 0, "final", "groups"], 4096),
    ("resource", "enrage", ["resources", "final_workers", 0], 0),
    ("outsider", "control", ["actors", 0, "control", "ranking", 6, "dps"], 1),
]


def check():
    verify(data)
    for label, model, keys, value in changes:
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            for p in data.glob("*.json"):
                (folder / p.name).symlink_to(p)
            timing = v.c.table(data / "time.csv")
            if model == "time":
                old = timing[0]
            else:
                target = folder / f"{model}-eu.json"
                doc = json.loads(target.read_bytes())
                target.unlink()
                old = doc
            for key in keys[:-1]:
                old = old[key]
            if old[keys[-1]] == value:
                raise ValueError(label)
            old[keys[-1]] = value
            if model != "time":
                target.write_text(json.dumps(doc))
                for t in timing:
                    if t["region"] == "eu" and t["method"] == model:
                        t["digest"] = sha256(target.read_bytes()).hexdigest()
            with (folder / "time.csv").open("w") as stream:
                writer = csv.DictWriter(stream, timing[0])
                writer.writeheader()
                writer.writerows(timing)
            try:
                verify(folder)
            except ValueError:
                print(label, "rejected")
            else:
                raise AssertionError(label)


if __name__ == "__main__":
    check()
