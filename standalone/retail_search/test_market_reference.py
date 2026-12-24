"""Compare the saved SimC screen with a separate full-domain SimC run."""

import json
from math import hypot
from statistics import NormalDist, mean
import unittest

from .final import Sample
from .market_reference import CASES, MANIFEST, ROOT, SAMPLES, load_case


def compare(name):
    data, digest = load_case(name)
    ref = json.loads((ROOT / f"ring_{name}_reference.json").read_bytes())
    screen = [row["sample"] for row in data["screen"]]
    n = len(screen)
    scores = ref["scores"]
    if (
        ref["name"] != name
        or ref["source_sha256"] != digest
        or ref["profile_sha256"] != data["sha256"]
        or any(ref[k] != MANIFEST[k] for k in ("build", "revision"))
        or len(scores) != n
        or any(
            s["seed"] != CASES[name] + i or s["n"] != SAMPLES
            for i, s in enumerate(scores)
        )
        or any(s["n"] != 100 for s in screen)
        or len({s["seed"] for s in screen + scores}) != 2 * n
    ):
        raise ValueError("Invalid reference provenance")

    def samples(rows):
        return [Sample.from_simc(s["n"], s["dps"], s["se"]) for s in rows]

    a, b = samples(screen), samples(scores)

    def leaders(values):
        return sorted(range(n), key=lambda i: -values[i].dps)[:5]

    top = leaders(a)
    if top != data["final"]["shortlist"]:
        raise ValueError("Different shortlist")
    best = leaders(b)[0]
    z = NormalDist().inv_cdf(1 - 0.01 / (n * (n - 1)))
    contenders = sum(b[best].dps - s.dps <= z * hypot(b[best].se, s.se) for s in b)
    return dict(
        count=n,
        top=top,
        reference=leaders(b),
        hit=best in top,
        contenders=contenders,
        dps_mae_pct=100 * mean(abs(x.dps / y.dps - 1) for x, y in zip(a[1:], b[1:])),
        gain_mae_pp=100
        * mean(abs(x.dps / a[0].dps - y.dps / b[0].dps) for x, y in zip(a[1:], b[1:])),
    )


class MarketReferenceTest(unittest.TestCase):
    def test_reference(self):
        for name in CASES:
            with self.subTest(name=name):
                self.assertEqual(
                    compare(name)["count"], {"frost": 39, "fury": 43}[name]
                )


if __name__ == "__main__":
    for name in CASES:
        print(name, compare(name))
