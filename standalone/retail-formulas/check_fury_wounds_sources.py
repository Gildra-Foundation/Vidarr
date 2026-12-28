"""Offline attribution of Deep Wounds gain error against the repeat samples.

The one- and two-bin forecasts predate the repeat. Four bins are a retrospective
diagnostic. No model or SimC subprocess is launched. The symmetric product
identity x1*y1 - x0*y0 = (x1-x0)*mean(y) + (y1-y0)*mean(x) separates
the two denominators, then cast rate and damage per cast at each endpoint.
These are signed accounting contributions, not estimates of causality.
"""

import argparse
from math import fsum
from pathlib import Path

import check_fury_wounds_repeat as repeat
from check_rotation_report import HERO_ONLY, require, rows, schema
import measure_fury_wounds as study
import verify_fury_wounds as wounds

SOURCES = {k: v for k, v in wounds.SOURCES.items() if k not in HERO_ONLY}
DIRECT = tuple(name for name in SOURCES if name != "auto")
SOURCES["wounds"] = ("deep_wounds",)


def split(dps, rate, reference_dps, reference_rate):
    """Split Rust minus SimC DPS, returning frequency and per-use contributions."""
    if rate == reference_rate == 0:
        require(dps == reference_dps == 0, "inactive cast with damage")
        return 0.0, 0.0
    # Damage per cast is unidentified if only one side casts the ability.
    require(min(rate, reference_rate) > 0, "missing per-cast observation")
    amount, reference = dps / rate, reference_dps / reference_rate
    return (
        (rate - reference_rate) * (amount + reference) / 2,
        (amount - reference) * (rate + reference_rate) / 2,
    )


def breakdown(old, new, off, on):
    """Account for each source using the total without the talent on its own side."""
    rust = 100 / float(old["dps"])
    simc = 100 / off["simc_dps"]
    scale = (rust + simc) / 2
    parts = {}
    for name in DIRECT:
        (action,) = SOURCES[name]
        terms, rates = [], []
        for model, sample in ((old, off), (new, on)):
            f = float(model[f"{name}_per_s"])
            observed = sample[f"simc_{action}_per_s"]
            rates.append(60 * (f - observed))
            terms.append(
                split(
                    float(model[f"{name}_dps"]),
                    f,
                    sample[f"simc_{action}_dps"],
                    observed,
                )
            )
        parts[name] = dict(
            off_per_min=rates[0],
            on_per_min=rates[1],
            rate=scale * (terms[1][0] - terms[0][0]),
            amount=scale * (terms[1][1] - terms[0][1]),
        )

    # Rust exports combined hand DPS without attack counts. Keep it separate.
    # Completed bleed ticks are not direct casts and use rolling tick weights.
    parts["auto"] = {}
    parts["wounds"] = {}
    for name, actions in SOURCES.items():
        diff = float(new[f"{name}_dps"]) - float(old.get(f"{name}_dps", 0))
        ref = fsum(on[f"simc_{a}_dps"] - off.get(f"simc_{a}_dps", 0) for a in actions)
        part = parts[name]
        part["normalization"] = (rust - simc) * (diff + ref) / 2
        part["total"] = rust * diff - simc * ref
        raw = scale * (diff - ref)
        if name in DIRECT:
            require(abs(part["rate"] + part["amount"] - raw) < 1e-10, name)
        else:
            part["raw"] = raw
    return parts


def summary(parts):
    return dict(
        rate=fsum(parts[k]["rate"] for k in DIRECT),
        amount=fsum(parts[k]["amount"] for k in DIRECT),
        auto=parts["auto"]["raw"],
        wounds=parts["wounds"]["raw"],
        normalization=fsum(p["normalization"] for p in parts.values()),
    )


def audit(folder):
    phase, four = folder / "phase", folder / "four"
    grids, actors = repeat.inputs(folder, phase)
    samples = repeat.audit(actors, folder / "repeat/execute.csv")
    extra = study.audit(four, 4, folder)[1]
    gains = repeat.gains((*grids, extra), samples)
    result = {}
    for i, (bins, source) in enumerate(((1, folder), (2, phase), (4, four))):
        # The study audits above validate file digests, grid sizes, paired
        # actors and all columns. Recover the raw rates omitted by cases().
        prior = (source if bins > 1 else study.EXECUTE) / study.BASE
        columns = schema(False, False, wounds.SOURCES)
        if bins > 1:
            columns.add("weapon_bins")
        old = {
            (r["profile"], r["branch"]): r
            for r in rows(prior.read_bytes(), prior.name, columns)
        }
        new = wounds.predictions(source / study.PREDICTION, bins)
        for pair, comparison in gains.items():
            off, on = (samples[*pair, enabled] for enabled in (0, 1))
            parts = breakdown(old[pair], new[pair], off, on)
            total = fsum(summary(parts).values())
            # Forecast damage components are rounded to six decimal places.
            require(abs(total - comparison["errors"][i]) < 1e-6, f"{bins} {pair} gain")
            result[bins, *pair] = parts
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=repeat.FOLDER)
    args = parser.parse_args()
    print(
        "Сравнение с повторной проверкой SimC. Четыре интервала исследованы ретроспективно."
    )
    print(
        "Сумма в п.п. по частоте прямых атак, урону за применение, автоатакам, кровотечению и нормировке. Последнее число — итог."
    )
    print(
        "Для каждой атаки указаны ошибки частоты без таланта и с ним в минуту, затем вклады частоты, урона и нормировки в п.п. и их сумма."
    )
    for (bins, profile, branch), parts in audit(args.folder).items():
        sums = summary(parts)
        print(
            bins,
            profile,
            branch,
            *(f"{v:+.6f}" for v in sums.values()),
            f"{fsum(sums.values()):+.6f}",
        )
        for name in DIRECT:
            print(f"  {name:8}", *(f"{v:+.6f}" for v in parts[name].values()))


if __name__ == "__main__":
    main()
