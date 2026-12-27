"""Replay finalist decisions from the recorded SimC samples without running SimC."""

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
