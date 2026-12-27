"""M93 independent full-fight controls on the archived Mountain Thane."""

import argparse
from collections import defaultdict
import csv
import json
from math import isclose, isfinite
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from .fury81_combat import SEED, args
from .fury81_probe import PROFILE, profile
from .fury81_rotation import CONSUMES, FILES, damage, priorities
from .fury81_stats import SOURCE, encode, purchases, reference
from .fury_build import Native
from .fury_report import write

TRIALS = 2000
STEM = "fury81-thane-m93"


def equipped(report):
    """Validate an explicit raw M70 report before reading any combat output."""
    sim = report["sim"]
    opts = sim["options"]
    settings = dict(
        iterations=TRIALS + 1,
        seed=SEED,
        threads=1,
        deterministic=0,
        desired_targets=1,
        optimal_raid=1,
        fixed_time=True,
        max_time=120,
        vary_combat_length=0,
        fight_style="Patchwerk",
    )
    if (
        report["git_revision"] != "18428cd"
        or not report["no_networking"]
        or any(opts[k] != v for k, v in settings.items())
    ):
        raise ValueError("wrong native fight")
    (actor,) = sim["players"]
    fields = dict(s.split("=", 1) for s in profile().splitlines())
    identity = dict(
        level=81,
        name=fields["warrior"],
        race="blood_elf",
        specialization="Fury Warrior",
        talents=fields["talents"],
        **CONSUMES,
    )
    expected = {k: v for k, v in fields.items() if ",id=" in v}
    if (
        any(actor[k] != v for k, v in identity.items())
        or {k: v["encoded_item"] for k, v in actor["gear"].items()} != expected
    ):
        raise ValueError("changed actor")
    data = actor["collected_data"]
    dps = data["dps"]
    if dps["count"] != TRIALS or data["fight_length"]["mean"] != 120:
        raise ValueError("missing fights")
    return actor


def native(binary, archived):
    if archived:
        return equipped(json.loads(archived.read_bytes()))
    with TemporaryDirectory() as work:
        subprocess.run(
            [binary, PROFILE, *args(TRIALS, SEED)],
            cwd=work,
            check=True,
            capture_output=True,
            timeout=240,
        )
        return equipped(json.loads((Path(work) / "report.json").read_bytes()))


def sample(text):
    """Read one Rust sample group and reject dropped or repeated records."""
    totals = {}
    observed = {"damage": {}, "casts": {}, "rage": {}}
    trace = []
    actions = priorities()
    for line in text.splitlines():
        kind, key, val, *tail = line.split()
        if kind == "total":
            if (
                totals
                or tail != [str(TRIALS)]
                or not (
                    float(key) > 0
                    and 0 <= float(val) < float("inf")
                    and isfinite(float(key))
                )
            ):
                raise ValueError("invalid totals")
            totals = dict(dps=float(key), se=float(val))
        elif kind == "trace":
            (rage,) = tail
            if (
                val not in actions
                or not 0 <= int(key) < 120000
                or not 0 <= float(rage) <= 100
            ):
                raise ValueError("invalid decision")
            trace.append((int(key), val, float(rage)))
        else:
            if key in observed[kind] or tail or not 0 <= float(val) < float("inf"):
                raise ValueError("invalid metric")
            observed[kind][key] = float(val)
    if not totals or not isclose(
        sum(observed["damage"].values()), totals["dps"], abs_tol=1e-6, rel_tol=0
    ):
        raise ValueError("missing damage")
    return dict(**totals, **observed, trace=trace)


def rust(exe, gear):
    return sample(
        subprocess.check_output(
            [exe, PROFILE, str(SEED), str(TRIALS)],
            input=encode(gear, "full"),
            text=True,
            timeout=120,
        )
    )


def opening(trial):
    # Different RNGs can miss, hit, or repeat the opening main hand.
    # Do not align a different trial or select a trajectory by outcome.
    with (SOURCE.parent / FILES[0]).open() as f:
        control = [r for r in csv.DictReader(f) if r["action"] != "wait"]
    rows = []
    for i, (native, (ms, name, rage)) in enumerate(
        zip(control[:10], trial[:10], strict=True)
    ):
        if i < 6 and (native["action"] != name or abs(int(native["ms"]) - ms) > 10):
            raise ValueError("changed opening")
        rows.append(
            dict(
                index=i,
                simc_ms=native["ms"],
                rust_ms=ms,
                simc_action=native["action"],
                rust_action=name,
                simc_rage=native["rage"],
                rust_rage=rage,
            )
        )
    if (
        len(rows) != 10
        or trial[1][2] not in (0.0, 7.6, 15.2)
        or not isclose(trial[4][2] - trial[1][2], 70.0)
    ):
        raise ValueError("unexpected opening rage")
    return rows


def breakdown(actor, result):
    native = defaultdict(float)
    names = {}
    for metric in damage(actor):
        key = str(metric["spell"])
        name = metric["source"].split("/")[-1]
        if key in ("0", "1"):
            key, name = "0", "auto_attack"
        if key == "435791":
            name = "lightning_strike"
        names[key] = name
        native[key] += metric["dps"]
    # Both Odyn MH children are named odyns_fury_mh in SimC.
    rust_damage = result["damage"].copy()
    rust_damage["385060"] += rust_damage.pop("385062")
    result = dict(result, damage=rust_damage)
    actions = priorities()
    casts = {
        a["name"]: a["num_executes"]["mean"]
        for a in actor["stats"]
        if a["name"] in actions and "num_executes" in a
    }
    # SimC counts swings on separate hands. The activation is present
    # only in the opening trace, so leave it out of mean action counts.
    result = dict(
        result, casts={k: v for k, v in result["casts"].items() if k != "auto_attack"}
    )
    rage = {
        k: sum(r["rage"][field] for r in actor["gains"] if "rage" in r)
        for k, field in (("gained", "actual"), ("overflow", "overflow"))
    }
    rage["spent"] = actor["collected_data"]["resource_lost"]["rage"]["mean"]
    rows = []
    for kind, expected in (("damage", native), ("casts", casts), ("rage", rage)):
        actual = result[kind]
        if expected.keys() != actual.keys():
            raise ValueError(
                f"{kind} coverage changed: {expected.keys() ^ actual.keys()}"
            )
        for key in sorted(expected):
            x, y = expected[key], actual[key]
            rows.append(
                dict(
                    metric=kind,
                    spell=key if kind == "damage" else "",
                    name=names.get(key, key),
                    simc=round(x, 6),
                    rust=round(y, 6),
                    delta=round(y - x, 6),
                )
            )
    return rows


def run(root, folder, exe, out, archived=None):
    binary = Native.ENCHANTS.executable(root)
    Native.ENCHANTS.verify(binary)
    actor = native(binary, archived)
    owned, _ = reference(binary, (), "bare")
    baseline = rust(exe, owned)
    dps = actor["collected_data"]["dps"]
    with SOURCE.open() as f:
        controls = list(csv.DictReader(f))
    rows = []

    def add(name, native_dps, se, result, receipt):
        actual = result["dps"]
        expected_gain = 100 * (native_dps / dps["mean"] - 1)
        gain = 100 * (actual / baseline["dps"] - 1)
        rows.append(
            dict(
                case=name,
                n=TRIALS,
                seed=SEED,
                simc=round(native_dps, 3),
                simc_se=round(se, 3),
                rust=round(actual, 3),
                rust_se=round(result["se"], 3),
                error_pct=round(100 * (actual / native_dps - 1), 6),
                simc_gain=round(expected_gain, 6),
                rust_gain=round(gain, 6),
                gain_error_pp=round(gain - expected_gain, 6),
                receipt=receipt,
            )
        )

    add("owned", dps["mean"], dps["mean_std_dev"], baseline, "")
    for (name, _, gear), ctl in zip(purchases(folder, owned), controls, strict=True):
        if (
            int(ctl["fights"]),
            int(ctl["seed"]),
            float(ctl["owned"]),
            float(ctl["owned_se"]),
        ) != (TRIALS, SEED, round(dps["mean"], 3), round(dps["mean_std_dev"], 3)):
            raise ValueError("market reference changed")
        add(name, float(ctl["dps"]), float(ctl["se"]), rust(exe, gear), ctl["receipt"])
    details = breakdown(actor, baseline)
    first = opening(baseline["trace"])
    out.mkdir(exist_ok=True, parents=True)
    for suffix, data in (("", rows), ("-details", details), ("-opening", first)):
        write(out / (STEM + suffix + ".csv"), data)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for key in ("root", "folder", "exe", "out"):
        p.add_argument(key, type=lambda s: Path(s).resolve())
    p.add_argument(
        "--archived",
        type=Path,
        help="Reuse a validated original M70 base.json instead of rerunning the equipped control.",
    )
    run(**vars(p.parse_args()))
