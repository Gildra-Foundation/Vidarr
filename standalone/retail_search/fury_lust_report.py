"""Pair native and Rust Bloodlust responses using the original auction keys."""

import argparse
import csv
from pathlib import Path
from statistics import mean

from .fury_rank import build, retained, profile, score
from .fury_lust_reference import N, SEED, cases


def compare(root, exe, reference, output):
    with reference.open() as f:
        rows = list(csv.DictReader(f))
    equip = build(root / "m60/coated.txt", root / "m56/answers.txt")
    lines = []
    inputs = list(cases(root))
    if len(rows) != 2 * len(inputs):
        raise ValueError("unpaired native controls")
    for i, c in enumerate(inputs):
        for state in (0, 1):
            row = rows[2 * i + state]
            fields = {k: str(v) for k, v in c.items() if k != "cmd"}
            if any(row[k] != v for k, v in fields.items()) or (
                int(row["n"]),
                int(row["seed"]),
                int(row["lust"]),
            ) != (N, SEED, state):
                raise ValueError("wrong auction, build or sample")
        changes = [(c["slot"], c["key"])] if c["slot"] else []
        line = retained(equip(changes), changes)
        if int(line.split()[1]) != c["haste"]:
            raise ValueError("haste drift")
        lines.append(line)
    actor = output.parent / "actor.simc"
    actor.write_text(profile())
    off, on = [score(exe, actor, lines, N, 4, bloodlust=b) for b in (False, True)]
    result = []
    for i, c in enumerate(inputs):
        native_off, native_on = (float(r["dps"]) for r in rows[i * 2 : i * 2 + 2])
        uplift = 100 * (on[i] / off[i] - 1)
        ref = 100 * (native_on / native_off - 1)
        gain = 100 * (on[i] / on[0] - native_on / float(rows[1]["dps"]))
        result.append(
            dict(
                case=c["case"],
                haste=c["haste"],
                off_dps=off[i],
                on_dps=on[i],
                rust_pct=uplift,
                simc_pct=ref,
                buff_error_pp=uplift - ref,
                dps_error_pct=100 * (on[i] / native_on - 1),
                gain_error_pp=gain,
            )
        )
    with output.open("w") as f:
        w = csv.DictWriter(f, fieldnames=list(result[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(result)
    print(
        "buff_mae_pp",
        mean(abs(r["buff_error_pp"]) for r in result),
        "gain_mae_pp",
        mean(abs(r["gain_error_pp"]) for r in result[1:]),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("root", "exe", "reference", "output"):
        p.add_argument(arg, type=lambda s: Path(s).resolve())
    compare(**vars(p.parse_args()))
