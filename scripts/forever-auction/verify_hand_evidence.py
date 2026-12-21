"""Mutation checks on copies of real baseline, faction and replay reports."""

import argparse
import json
from copy import deepcopy
from pathlib import Path

from inventory import WOWSIMS
from review_native_hands import require, review, validate_baselines
from variants import MarketCatalog
from verify_dev_gear import check
from verify_dev_hands import CASES, SLOTS
from verify_native_drops import controls


def primary(before, proof):
    require(
        len(before) == len(proof["rows"]) == len(CASES) == 11
        and proof["iterations"] == 750
        and proof["seed"] == 3241701
        and proof["engine"] == WOWSIMS
        and proof["revision"] == "341b62ae407a4d4d815517901a785bf578651098",
        "Different release",
    )
    for case, run, row in zip(CASES, before, proof["rows"], strict=True):
        w = run["bestDps"]
        check(w, run)
        idx = case["index"]
        require(
            run["engineRevision"] == WOWSIMS
            and run["engine"] == "WoWSims Forever"
            and run["revision"] == proof["revision"]
            and run["source"] == "loot"
            and run["mode"] == "full"
            and run["budgetCopper"] == w["copper"] == 0
            and w["purchases"] == w["lots"] == []
            and run["scored"] == case["scored"]
            and run["simulationFights"] == 750 * run["scored"]
            and run["slots"] == [idx]
            and run["locations"] == [case["location"]]
            and run["domainExhausted"] is True
            and run["foreignGuestHTTP"] == 404
            and set(run["native"]) == {"unsupported"}
            and run["native"]["unsupported"] is True,
            "Different query or access",
        )
        (change,) = w["changes"]
        require(
            run["spec"] == row["spec"] == case["spec"]
            and row["goal"] == "bestDps"
            and change["slot"] == SLOTS[idx]
            and change["acquisition"] == "loot"
            and change["oldItem"] == ({"id": case["old"]} if case["old"] else {})
            and change["item"] == {"id": case["item"]}
            and row["changes"] == {str(idx): change["item"]}
            and [(r["location"], r["npcId"]) for r in change["sources"]]
            == [(case["location"], case["npc"])],
            "Different equipment or location",
        )
        require(
            all(
                abs(a - b) < 1e-8
                for a, b in [
                    (run["baselineDps"], row["baseline"]),
                    (w["dps"], row["dps"]),
                    (w["gain"], row["gain"]),
                    (w["gainStandardError"], row["standardError"]),
                ]
            ),
            "Different combat measurements",
        )


def mutations(data, validate, edits):
    validate(data)
    failed = []
    for path, bad in edits:
        altered = deepcopy(data)
        node = altered
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = bad
        try:
            validate(altered)
        except ValueError:
            failed.append(path)
        else:
            raise ValueError(f"Undetected change at {path}")
    return failed


def verify(database, bundle, reports):
    catalog = MarketCatalog.load(database)
    profiles = dict(controls(bundle, catalog))

    def read(name):
        return json.loads((reports / f"forever-{name}.json").read_bytes())

    checks = {}
    checks["baselines"] = mutations(
        read("baselines"),
        lambda d: validate_baselines(d, profiles),
        [
            (["iterations"], 1),
            (["rows", 1, "effective", "main_hand", 1], "no fallback"),
            (["rows", 13, "effective", "main_hand", 0], None),
            (["rows", 4, "effective", "ranged", 1], ""),
            (["rows", 0, "gear", "main_hand"], 0),
            (["rows", 10, "observed"], "f" * 64),
        ],
    )
    checks["orc"] = mutations(
        read("hands-orc"),
        lambda d: review(d, catalog, profiles, True),
        [
            (["iterations"], 1),
            (["rows", 0, "routes", 0, 1], 999),
            (["rows", 1, "record"], "f" * 64),
            (["rows", 0, "spec"], "warrior-fury"),
            (["rows", 0, "slot"], "head"),
            (["rows", 2, "probe"], "a" * 64),
            (["excluded", "9404"], "approved"),
        ],
    )
    checks["placements"] = mutations(
        read("hands"),
        lambda d: review(d, catalog, profiles, False),
        [
            (["rows", 0, "observed"], "f" * 64),
            (["excluded", "6447"], "Additional item effects"),
            (["excluded", "9401"], "Additional scaling effects"),
            (["excluded", "15964"], "No verified native placement"),
            (["rejected", "rogue-combat/5196/off_hand"], "Unknown"),
            (["rows", 5, "routes"], []),
        ],
    )
    checks["primary"] = mutations(
        [read("hands-before"), read("hands-primary")],
        lambda d: primary(*d),
        [
            ([0, 0, "foreignGuestHTTP"], 200),
            ([0, 5, "native", "unsupported"], 1),
            ([0, 6, "simulationFights"], 749),
            ([0, 0, "bestDps", "changes", 0, "oldItem", "id"], 1),
            ([0, 1, "bestDps", "changes", 0, "sources", 0, "npcId"], 1),
            ([1, "rows", 8, "standardError"], 100),
            ([1, "rows", 9, "gain"], 1),
            ([1, "rows", 10, "changes"], {}),
        ],
    )
    (reports / "forever-hands-rejections.json").write_text(
        json.dumps(checks, indent=2) + "\n"
    )
    print("Rejected", sum(map(len, checks.values())), "altered reports")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database", "bundle", "reports"):
        parser.add_argument("--" + key, type=Path, required=True)
    verify(**vars(parser.parse_args()))
