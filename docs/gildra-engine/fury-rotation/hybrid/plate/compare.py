"""Check the exact TSV of pre- and post-extraction release builds on Linux."""

import csv
from hashlib import sha256
from pathlib import Path
import sys

from measure_fury_combined import CASES, HYBRID, MARKETS, PARAMS, measure, trials


def cases():
    for name, realm, trial, mode, seed, filename in trials():
        if trial:
            continue
        yield name, realm, mode, 10_000_000, 8, seed, 4096, filename
        if name != "Elkardia":
            continue
        for other in [
            "static",
            "curve",
            "pick",
            "adaptive",
            "confirm",
            "paired",
            "full",
        ]:
            budget = 742_500 if other == "full" else 10_000_000
            sampled = other not in ("static", "curve")
            yield name, realm, other, budget, 1, seed if sampled else 0, (
                32 if sampled else 0
            ), None

    # Exercise the unresolved branch with a deliberately small first pass.
    yield "Elkardia", 3676, "combined", 10_000_000, 1, 56113, 32, None


def main(before, after):
    builds = {"before": Path(before).resolve(), "after": Path(after).resolve()}
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(
        [
            "name",
            "realm",
            "mode",
            "budget",
            "workers",
            "seed",
            "groups",
            "build",
            *PARAMS,
            "sha256",
            "bytes",
            "refined",
        ]
    )
    for name, realm, mode, budget, workers, seed, groups, archive in cases():
        args = [
            "--profile",
            CASES[name],
            mode,
            MARKETS[realm][0],
            str(budget),
            str(workers),
        ]
        if groups:
            args += [str(seed), str(groups), "32"]
        runs = {}
        for tag, exe in builds.items():
            raw, stats = measure([exe, *args])
            runs[tag] = raw
            out.writerow(
                [
                    name,
                    realm,
                    mode,
                    budget,
                    workers,
                    seed,
                    groups,
                    tag,
                    *(stats[k] for k in PARAMS),
                    sha256(raw).hexdigest(),
                    len(raw),
                    int(b"\nrefined\t" in raw),
                ]
            )
        if runs["after"] != runs["before"]:
            raise ValueError(f"{name} {realm} {mode} mismatched")
        if not archive and mode == "combined" and b"\nrefined\t" not in runs["after"]:
            raise ValueError("unresolved check missing")
        if (
            archive
            and runs["after"] != (HYBRID / "combined/runs" / archive).read_bytes()
        ):
            raise ValueError(f"{archive} mismatched")


if __name__ == "__main__":
    main(*sys.argv[1:])
