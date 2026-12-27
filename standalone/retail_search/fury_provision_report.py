"""Recheck M73 at full raid settings with independent armor and provisions."""

import argparse
from pathlib import Path
from statistics import mean

from .fury_passive_report import inputs, controls, compare
from .fury_lust_reference import N
from .fury_rank import score
from .fury_report import write
from .fury_slot_combat import profile


def run(root, exe, docs, workers):
    actor = root / "m76/actor.simc"
    actor.parent.mkdir(exist_ok=True)
    actor.write_text(profile())
    rows = list(inputs(root, venom=True))
    ref = controls(docs / "fury-passive-simc-m73.csv", {c["case"]: c for c, _ in rows})
    sample = {}
    for mode in ("raid", "native"):
        scores = score(
            exe,
            actor,
            [line for _, line in rows],
            N,
            workers,
            bloodlust=True,
            raid="combined,skyfury",
            provisions=mode == "native",
        )
        sample.update(
            {(c["case"], mode): dps for (c, _), dps in zip(rows, scores, strict=True)}
        )
    report = list(compare(sample, ref, "raid"))
    write(docs / "fury-provisions-rust-m76.csv", report)
    for mode in ("raid", "native"):
        group = [r for r in report if r["mode"] == mode]
        print(
            mode,
            group[0],
            "gain_mae_pp",
            mean(abs(r["gain_error_pp"]) for r in group if r["case"] != "base"),
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("root", "exe", "docs"):
        p.add_argument(arg, type=lambda s: Path(s).resolve())
    p.add_argument("--workers", type=int, default=4)
    run(**vars(p.parse_args()))
