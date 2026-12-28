"""Audit Fury at 15% health with one or two weapon phase bins.

Both sets use the Five rage grid. Pair each rank with Abandon at the
same resolution and use the same archived SimC references for both sets.
No executable is invoked and no data are written.
"""

import argparse
from hashlib import sha256
from pathlib import Path
from statistics import mean

from check_rotation_report import DEFAULT, number, require, rows
import measure_fury_abandon as abandon
import measure_fury_berserker as berserker
import measure_fury_cooldowns as study
import verify_fury_rotation as base


def two_bins(folder, series, name, reference):
    """Check all rows in the archived file, including the unused Thane controls."""
    fields = series.prediction_fields(15) | {"weapon_bins"}
    expected = {key for key in reference if key[0] == 15}
    cases = {}
    for row in rows((folder / name).read_bytes(), name, fields):
        base.check(row, grid="Five", weapon_bins="2", heroes="0", execute_phase="1")
        require(
            all(row[k] in series.choices.get(k, ("0", "1")) for k in series.flags),
            f"{name} invalid control flags",
        )
        flags = tuple(int(row[k]) for k in series.flags)
        key = 15, row["profile"], row["branch"], *flags
        require(key in expected and key not in cases, f"{name} invalid case {key}")
        control = series.adapter.Control(15, *flags)
        control.validate(row["branch"], False, True)
        require(0 < int(row["states"]) <= int(row["links"]), f"{name} graph")
        data = {
            k: number(v, name)
            for k, v in row.items()
            if k not in ("profile", "branch", "grid")
        }
        series.check(data, row["branch"], control, f"{name} {key}")
        cases[key] = data
    require(cases.keys() == expected, f"{name} incomplete cases")
    return cases


def differences(predictions, baseline, references, original):
    """Signed errors in percent, percentage points, casts/second and stacks."""
    errors = {}
    for key, ref in references.items():
        health, profile, branch, reck, avatar, rank = key
        if health != 15:
            continue
        row, prior = predictions[key], baseline[key[:-1]]
        ctl = berserker.verify.Control(health, reck, avatar, rank)
        actor = berserker.verify.actor(profile, branch, ctl)
        suffix = "".join(f"/{entry}:{value}" for entry, value in ctl.spec_ranks.items())
        old = abandon.verify.actor(
            profile, branch, abandon.verify.Control(health, reck, avatar)
        )
        require(
            actor.count(suffix) == 1 and actor.replace(suffix, "") == old,
            f"{key} baseline actor mismatch",
        )
        # Rank 1 affects damage only. A phase mismatch changes these
        # flows even if a CSV has been relabelled and its digest updated.
        if rank == 1:
            for field in (
                "rampage_per_s",
                "execute_per_s",
                "generated",
                "spent",
                "wasted",
            ):
                require(
                    abs(row[field] - prior[field]) <= 1.01e-8, f"{key} baseline {field}"
                )
        errors[profile, rank] = (
            100 * (row["dps"] / ref["simc_dps"] - 1),
            100
            * (
                row["dps"] / prior["dps"]
                - ref["simc_dps"] / original[key[:-1]]["simc_dps"]
            ),
            row["rampage_per_s"] - ref["simc_rampage_per_s"],
            row["berserk_mean_stacks"] - ref["simc_berserk_mean_stacks"],
        )
    require(len(errors) == 8, "expected both profiles and four ranks")
    return errors


def reuse(folder, runs):
    """Match both optimized output digests to the original frozen files."""
    fields = {"file", "seconds", "max_rss_kib", "sha256"}
    path = folder / "reuse" / study.MANIFEST
    records = list(rows(path.read_bytes(), str(path), fields))
    require(len(records) == 2, "expected two phases")
    for record, original in zip(records, runs[:2], strict=True):
        require(
            record["file"] == original["file"]
            and record["sha256"] == original["sha256"]
            and number(record["seconds"], "time") > 0
            and int(record["max_rss_kib"]) > 0,
            "changed forecast or invalid timing",
        )
    return records


def repeat(folder, one, two):
    """Independent higher-sample comparisons at the two frozen resolutions."""
    path = folder / "repeat" / "execute.csv"
    fields = {
        "profile",
        "rank",
        "actor_sha256",
        "seed",
        "n",
        "seconds",
        "dps",
        "dps_two",
        "simc_dps",
        "simc_se",
        "elapsed_s",
    }
    expected = {("low", 0), ("low", 4), ("high", 0), ("high", 2), ("high", 4)}
    actual = {}
    for row in rows(path.read_bytes(), str(path), fields):
        profile, rank = row["profile"], int(row["rank"])
        pair = profile, rank
        require(pair in expected and pair not in actual, "unexpected repeat")
        m = berserker if rank else abandon
        flags = (1, 0, rank) if rank else (1, 0)
        key = (15, profile, "slayer", *flags)
        actor = m.verify.actor(profile, "slayer", m.verify.Control(15, *flags))
        base.check(
            row,
            actor_sha256=sha256(actor.encode()).hexdigest(),
            seed="301902",
            n="1800",
            seconds="1260",
        )
        data = {
            k: number(v, k)
            for k, v in row.items()
            if k not in ("profile", "actor_sha256")
        }
        require(
            data["dps"] == one[key]["dps"]
            and data["dps_two"] == two[key]["dps"]
            and min(data[k] for k in ("elapsed_s", "simc_dps", "simc_se")) > 0,
            "changed repeat forecast or invalid measurement",
        )
        actual[pair] = data
    require(actual.keys() == expected, "incomplete repeat")
    return actual


def audit(folder=DEFAULT / "berserker", baseline=DEFAULT / "abandon"):
    _, original = abandon.audit(baseline)
    runs, refs = berserker.audit(folder)
    name = "berserker-15.csv"
    first = next(record for record in reuse(folder, runs) if record["file"] == name)
    precision = folder / "precision"
    archive = baseline / "precision"
    (second,) = study.manifest(precision, [], name)
    study.manifest(archive, [archive / "abandon-5.csv"], "abandon-thresholds.csv")
    prior = two_bins(archive, abandon.SERIES, "abandon-5.csv", original)
    refined = two_bins(precision, berserker.SERIES, name, refs)
    repeat(folder, original | refs, prior | refined)
    return (
        (1, first, differences(refs, original, refs, original)),
        (2, second, differences(refined, prior, refs, original)),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=DEFAULT / "berserker")
    args = parser.parse_args()
    for bins, run, errors in audit(args.folder):
        print(
            f"weapon_bins={bins}  {len(errors)} пар  {run['seconds']} с  {run['max_rss_kib']} КиБ"
        )
        names = (
            "DPS, %",
            "Прирост, п.п.",
            "Rampage, применений/с",
            "Среднее число стаков Berserk",
        )
        for name, values in zip(names, zip(*errors.values()), strict=True):
            absolute = list(map(abs, values))
            print(
                f"{name}  средняя абсолютная ошибка {mean(absolute):.8f}  максимум {max(absolute):.8f}"
            )


if __name__ == "__main__":
    main()
