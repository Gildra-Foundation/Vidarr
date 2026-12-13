"""Cross-check DEV fallback with a complete enumeration by the standalone engine."""

import json
import math
from pathlib import Path

from gear_hand_audit import digest

FIELDS = ("healing", "absorption", "dtps", "dtpsStandardError", "deaths", "samples")


def same(actual, expected):
    return actual["profile"] == expected["profile"] and all(
        math.isclose(actual[key], expected[key], abs_tol=1e-6, rel_tol=0)
        for key in FIELDS
    )


def compare(before, after):
    change = after["dtps"] - before["dtps"]
    margin = 1.96 * (after["dtpsStandardError"] + before["dtpsStandardError"])
    if before["deaths"] or after["deaths"]:
        return "deaths"
    return "uncertain" if abs(change) <= margin else "lower" if change < 0 else "higher"


def verified(direct, observed):
    if digest(
        direct
    ) != "c0adfe222c50fccc3925c4604423b4f6b9da085d1d874ca1cc32d9e80a1dffaa" or [
        r["spec"] for r in observed
    ] != [268, 581]:
        return False
    ranking = [
        [
            r["spec"],
            sorted(
                (x["itemId"], x["slot"], x["percent"], x["gain"]) for x in r["rows"]
            ),
        ]
        for r in observed
    ]
    if (
        digest(ranking)
        != "12a987d70eda6ed30077260483f882e4ce7f5fb9c4bf8eecc321611d2d358e21"
    ):
        return False
    for report in observed:
        spec = report["spec"]
        source = {r["itemId"]: r for r in direct["rows"] if r["spec"] == spec}
        rows = report["rows"]
        if (
            report["executions"] != 8
            or sorted(r["itemId"] for r in rows) != sorted(set(source) - {0})
            or {r["itemId"] for r in rows if r["prior"]} != {159327, 251135}
        ):
            return False
        reference = {r["profile"]: r for r in source[0]["trials"]}
        for slot in ("WRIST", "FEET"):
            options = [r for r in rows if r["slot"] == slot]
            if len(options) != 3:
                return False
            # Enumerate even options the app could omit after its first success.
            ranked = sorted(
                options, key=lambda r: (-r["percent"], -r["gain"], r["itemId"])
            )
            passed = []
            for row in ranked:
                candidate = source[row["itemId"]]
                if row["percent"] <= 0 or candidate["slot"] != slot:
                    return False
                trials = {t["profile"]: t for t in candidate["trials"]}
                outcomes = {p: compare(reference[p], trials[p]) for p in reference}
                if all(value in ("uncertain", "lower") for value in outcomes.values()):
                    passed.append(row)
            if (
                not passed
                or passed[0]["itemId"] != {"WRIST": 251135, "FEET": 251153}[slot]
                or options[0] != passed[0]
            ):
                return False
            for index, row in enumerate(ranked):
                if row["eligible"] != (row == passed[0]):
                    return False
                if index > ranked.index(passed[0]):
                    if "tank" in row or "comparisons" in row:
                        return False
                    continue
                trials = {t["profile"]: t for t in source[row["itemId"]]["trials"]}
                if (
                    len(row["tank"]) != 2
                    or len(row["comparisons"]) != 2
                    or {r["before"]["profile"] for r in row["tank"]} != set(reference)
                ):
                    return False
                for run, decision in zip(row["tank"], row["comparisons"], strict=True):
                    profile = run["before"]["profile"]
                    before, after = reference[profile], trials[profile]
                    if (
                        run["engine"] != "SimulationCraft 1210-01 · 8845492"
                        or not same(run["before"], before)
                        or not same(run["after"], after)
                        or decision["kind"] != compare(before, after)
                        or not math.isclose(
                            decision["delta"],
                            after["dtps"] - before["dtps"],
                            rel_tol=0,
                            abs_tol=1e-6,
                        )
                        or not math.isclose(
                            decision["margin"],
                            1.96
                            * (
                                before["dtpsStandardError"] + after["dtpsStandardError"]
                            ),
                            rel_tol=0,
                            abs_tol=1e-6,
                        )
                    ):
                        return False
    return True


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path)
    folder = parser.parse_args().reports
    if not verified(
        json.loads((folder / "tank-direct-alternatives.json").read_bytes()),
        json.loads((folder / "tank-alternatives.json").read_bytes()),
    ):
        raise SystemExit("Incorrect tank fallback or non-reproducible measurements")
    print("PASS 28 direct encounters, 16 DEV runs, 4 winning replacements")
