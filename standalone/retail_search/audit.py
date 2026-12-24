"""Replay finalist decisions from the recorded SimC samples without running SimC."""

from pathlib import Path
import json
from .final import _run, Sample
from . import paired


def audit(run, limits, seed, *, split=False, paired_block=None, baseline=None):
    if run.get("baseline") != baseline or (
        paired_block is not None and baseline is not None
    ):
        raise ValueError("Unexpected baseline")
    if run.get("split", False) is not split:
        raise ValueError("Unexpected split policy")
    batches = [b for r in run["rounds"] for b in r["batches"]]
    if run.get("paired_block") != paired_block or (paired_block is not None and split):
        raise ValueError("Unexpected pairing policy")

    def index(key, seed):
        return seed if paired_block is None else (key, seed)

    records = {index(b["key"], b["seed"]): b for b in batches}
    if len(records) != len(batches):
        raise ValueError("Repeated seed")

    def lookup(key, n, s):
        if index(key, s) not in records:
            raise ValueError("Missing seed")
        sample = records[index(key, s)]
        if sample["key"] != key:
            raise ValueError("Wrong candidate")
        return sample

    if paired_block is None:
        replay = _run(
            run["shortlist"],
            lookup,
            limits,
            seed,
            Sample,
            split=split,
            baseline=baseline,
        )
    else:
        replay = paired._run(
            run["shortlist"], lookup, limits, seed, paired_block, Sample
        )
    # JSON object keys turn numeric IDs into strings.
    replay = json.loads(json.dumps(replay))
    run = json.loads(json.dumps(run))
    if not 0 < run["seconds"] < float("inf"):
        raise ValueError("Invalid wall time")
    for field in replay:
        if field != "seconds" and run[field] != replay[field]:
            raise ValueError(field)


def report():
    root = Path(__file__).resolve().parents[1]
    for j, name in enumerate(["Elkardia", "MID1", "MID2", "ratings"]):
        if j == 3:
            data = json.loads(
                (root / "retail-formulas/adaptive_ratings.json").read_text()
            )
            limits = (500, 2000, 10000)
            adaptive_seed, fixed_seed = 7320000, 7310000
            audit(data["full"], (10000,), 7330000)
            screen = data["screen"]
            if len(screen) != 24 or any(
                r["n"] != 3000 or r["seed"] != 7340000 + i for i, r in enumerate(screen)
            ):
                raise ValueError("screen")
            if (
                sorted(range(24), key=lambda i: (-screen[i]["dps"], i))[:5]
                != data["full"]["shortlist"]
            ):
                raise ValueError("full shortlist")
            predicted = data["predicted"]
            shortlist = sorted(range(24), key=lambda i: (-predicted[str(i)], i))[:5]
            reference = data["full"]["winner"]
        else:
            folder = root / "fury-poc"
            data = json.loads((folder / f"adaptive_{name}.json").read_text())
            old = json.loads((folder / f"hybrid_{name}.json").read_text())
            shortlist = old["hybrid"]["shortlist"]
            reference = old["full"]["winner"]
            limits = (250, 750, 2500)
            adaptive_seed, fixed_seed = 7100000 + j * 100, 7200000 + j * 100
        a, f = data["adaptive"], data["fixed"]
        if a["shortlist"] != shortlist or f["shortlist"] != shortlist:
            raise ValueError(name)
        audit(a, limits, adaptive_seed)
        audit(f, limits[-1:], fixed_seed)
        print(
            name,
            "fights",
            a["fights"],
            f["fights"],
            "active",
            [len(r["batches"]) for r in a["rounds"]],
            "seconds",
            round(a["seconds"], 3),
            round(f["seconds"], 3),
            "winner",
            a["winner"],
            "matches fixed",
            a["winner"] == f["winner"],
            "matches full",
            a["winner"] == reference,
            "resolved",
            a["resolved"],
        )


if __name__ == "__main__":
    report()
