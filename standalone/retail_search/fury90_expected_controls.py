"""Complete both 2,000-fight samples for all formula-proposed jewelry, offline."""

from pathlib import Path
import argparse
import json
from hashlib import sha256
from .fury90_joint_audit import read
from .fury90_joint_union import consistent, simulate
from .fury90_passive_report import restore
from .fury90_picker import flatten, ratios
from .fury90_expected_report import NAME


def controls(root, out, replay=False):
    market = root / NAME
    f = market / "picker"
    raw = (f / "baskets.jsonl").read_bytes()
    info = json.loads((f / "run.json").read_bytes())
    if (
        info["mode"] != "formula"
        or sha256(raw).hexdigest() != info["baskets"]["sha256"]
    ):
        raise ValueError("unverified supplemental sample")
    added = {}
    for row in map(json.loads, raw.splitlines()):
        scope = row["snapshot"], row["realm"]
        plan = restore(market, {scope: ((), {})}, row)
        pool = added.setdefault(scope, {})
        if plan.picks or plan.commands in pool:
            raise ValueError("expected a unique regional jewelry purchase")
        pool[plan.commands] = plan
    jobs = flatten(added)
    samples = []
    for name, seed in (("m96-baskets", 478171), ("m100-repeat", 661921)):
        original = read(root / name / "native/scores.jsonl", 2000, seed)
        missing = {k: v for k, v in jobs.items() if k not in original}
        print(seed, len(missing), "new controls", flush=True)
        if missing:
            new = simulate(root, out / name, missing, 2000, seed, 6, replay, True)
            consistent(original, new)
            original.update(new)
        ratios(jobs, {k: original[k] for k in [(), *jobs]})
        samples.append(original)
    a, b = samples
    if a.keys() != b.keys():
        raise ValueError("incomplete second sample")
    return added, {k: (a[k]["dps"] + b[k]["dps"]) / 2 for k in a}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    args.out.mkdir()
    controls(args.root.resolve(), args.out.resolve())
