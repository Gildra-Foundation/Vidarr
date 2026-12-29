"""Two fresh checks of the locked level-81 shortlists after the full comparison."""

from math import hypot
from pathlib import Path
import json
import sys
from unittest.mock import patch
from decisions import audit_market, market, replay, need

generate = market.generate
for label, seed in [("deep_a", 70414091), ("deep_b", 70425067)]:
    market.TRIALS[label] = ("plate", seed, 4096)
audit_market.TRIALS = market.TRIALS


def early(folder):
    for case in generate(folder):
        if case["level"] == "81":
            yield case


def check(root):
    data, _ = audit_market.raw(root / "runs", schedule=market.ORDER[:2])
    _, lots, classes = replay.market()
    series = {}
    for label, logline in zip(
        ("deep_a", "deep_b"),
        (root / "fresh/runs.jsonl").read_text().splitlines(),
        strict=True,
    ):
        log = json.loads(logline)
        blob = (root / "fresh" / (label + ".json")).read_bytes()
        need(
            log["label"] == label
            and log["digest"] == audit_market.sha256(blob).hexdigest(),
            label,
        )
        rows = json.loads(blob)
        need(
            len(rows) == 2 and log["complete"]["jobs"] == [x["summary"] for x in rows],
            label,
        )
        series[label] = rows
    for i in range(2):
        p, c = data["plate"][i], data["control"][i]
        key = p["actor"]["race"]
        name, index = "chest", 4

        def entry(items):
            result = next(row for row in items if row["index"] == index)
            need(result["lots"] == [0, 1860918173], key)
            return result

        print(key, name, index)
        initial = entry(p[p["summary"]["stage"]]["ranking"])
        control = entry(c["control"]["ranking"])

        def compare(tag, a, b):
            diff = a["gain_pct"] - b["gain_pct"]
            se = hypot(a["se_pp"], b["se_pp"])
            print(tag, a["gain_pct"], b["gain_pct"], diff, se, diff / se)

        compare("pilot-control", initial, control)
        estimates = []
        for label in ("deep_a", "deep_b"):
            v = series[label][i]
            _, seed, n = market.TRIALS[label]
            need(v["frozen"] == dict(p["frozen"], seed=seed, groups=n), label)
            ranks = audit_market.check_scores(key, v, c, label, lots, classes)
            print(
                label,
                "leader",
                ranks[0]["index"],
                "unresolved",
                v["summary"]["unresolved"],
            )
            estimates.append(entry(ranks))
        compare("a-b", *estimates)


if __name__ == "__main__":
    root = Path(sys.argv[1])
    if len(sys.argv) == 3:
        with patch.object(market, "generate", early):
            market.collect(
                Path(sys.argv[2]).resolve(), root / "fresh", schedule=market.ORDER[3:5]
            )
    check(root)
