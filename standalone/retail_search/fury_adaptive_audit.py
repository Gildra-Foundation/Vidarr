"""Measure the live two-pass path, then extend the independent M78 final."""

import argparse
import json
from pathlib import Path

from .fury_benchmark import measure
from .fury_build import Native
from .fury_comparison import verified
from .fury_confirm import run as confirm
from .fury_guard_refine import FINAL, SEED
from .fury_picker import decisions
from .fury_report import write
from .fury_union import evaluate


def ranked(path):
    data = {int(k): v for k, v in json.loads(path.read_bytes()).items()}
    if len(data) != 7 or any(len(group) != 16 for group in data.values()):
        raise ValueError("incomplete second pass")
    return data


def samples(path, depth, seed):
    with path.open() as f:
        rows = list(map(json.loads, f))
    checks = {tuple(x["cmd"]): x for x in rows}
    if (
        () not in checks
        or len(checks) != len(rows)
        or any((x["n"], x["seed"]) != (depth, seed) for x in rows)
    ):
        raise ValueError("invalid native controls")
    return checks


def errors(groups, checks, fallback):
    base = checks[()]["dps"]
    seen = {}
    for realm, rows in groups.items():
        for position, r in enumerate(rows[:5], 1):
            (cmd,) = r["commands"]
            value = checks[cmd,]["dps"]
            slot, key, auction, price, item = r["parts"][0]
            if seen.setdefault(cmd, r["ratio"]) != r["ratio"]:
                raise ValueError("inconsistent prediction")
            yield dict(
                realm=realm,
                position=position,
                slot=slot,
                key=key,
                item=item,
                auction=auction,
                cost_copper=price,
                engine="simc" if cmd in fallback else "rust",
                predicted_pp=round(100 * (r["ratio"] - 1), 6),
                reference_pp=round(100 * (value / base - 1), 6),
                gain_error_pp=round(100 * (r["ratio"] - value / base), 6),
            )


def audit(root, exe, docs, run, balanced=False):
    stage = "m80" if balanced else "m79"
    initial = 7 if balanced else 10
    out = root / stage
    out.mkdir(exist_ok=True)
    if run:
        timing = measure("adaptive", root, out, exe, 6, initial=initial)
        (out / "time.json").write_text(json.dumps(timing) + "\n")
    timing = json.loads((out / "time.json").read_bytes())
    folder = out / "adaptive"
    coverage = json.loads((folder / "coverage.json").read_bytes())
    if (coverage["rust_trials"], coverage["native_trials"]) != (initial, 20):
        raise ValueError("incorrect trial budget")
    adaptive = ranked(folder / "refine/ranked.json")
    short = samples(folder / "confirm.jsonl", 750, 181003)
    actual = list(decisions(adaptive, list(short.values())))
    if actual != json.loads((folder / "decisions.json").read_bytes()):
        raise ValueError("unverified decision")
    arms = {
        "native": verified(root / "m76/bench/native")[0],
        "guarded": verified(root / "m77/guarded")[0],
        "refined": ranked(root / "m78/ranked.json"),
        "adaptive": adaptive,
    }
    if balanced:
        arms["balanced"] = arms["adaptive"]
        arms["adaptive"] = ranked(root / "m79/adaptive/refine/ranked.json")
    if any(set(a) != set(adaptive) for a in arms.values()):
        raise ValueError("different markets")
    checks = samples(root / "m78/confirm.jsonl", FINAL, SEED)

    def jobs(screens):
        return {()} | {
            tuple(row["commands"])
            for a in screens
            for group in a.values()
            for row in group[:5]
        }

    if set(checks) != jobs([arms[k] for k in ("native", "guarded", "refined")]):
        raise ValueError("incomplete independent final")
    missing = jobs(arms.values()) - checks.keys()
    if missing:
        confirm(
            root, out, FINAL, 6, SEED, commands=sorted(missing), version=Native.ENCHANTS
        )
        extra = samples(out / "confirm.jsonl", FINAL, SEED)
        if set(extra) != missing | {()} or extra[()] != checks[()]:
            raise ValueError("new native baseline drift")
        checks.update(extra)
    fallback = json.loads((folder / "fallback/reasons.json").read_bytes())
    write(
        docs / f"fury-predictions-{stage}.csv", list(errors(adaptive, checks, fallback))
    )
    report = list(evaluate(arms, checks))
    write(docs / f"fury-union-{stage}.csv", report)
    write(docs / f"fury-times-{stage}.csv", [timing])
    print(
        "additional native commands",
        len(missing),
        "confirmed",
        len(checks),
        "wall_s",
        timing["wall_s"],
    )
    for name in arms:
        group = [r for r in report if r["arm"] == name]
        print(name, sum(r["hit"] for r in group), max(r["loss_pp"] for r in group))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("root", "exe", "docs"):
        p.add_argument(arg, type=lambda s: Path(s).resolve())
    p.add_argument("--measure", action="store_true", dest="run")
    p.add_argument("--balanced", action="store_true")
    audit(**vars(p.parse_args()))
