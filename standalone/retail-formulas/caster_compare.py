"""Compare complete Rust estimates to matching, independently seeded actor DPS."""

import csv, json, sys, math
from pathlib import Path
from caster_fights import PROFILES, REVISION, RUNS


def compare(predictions, reference, seed):
    expected = {(spec, i) for spec in PROFILES for i in [0, 1]}
    rows = {}
    for x in predictions:
        key = (int(x["spec"]), int(x["removed"]))
        if key in rows or not math.isfinite(float(x["dps"])) or float(x["dps"]) <= 0:
            raise ValueError(key)
        rows[key] = x
    if set(rows) != expected:
        raise ValueError("incomplete rotation estimates")
    result = {}
    for ref in reference:
        spec, i = key = (ref["spec"], ref["removed"])
        if (
            key in result
            or key not in rows
            or ref["revision"] != REVISION
            or ref["profile"] != rows[key]["profile"]
            or ref["seed"] != seed + 10000 * spec + i
            or ref["n"] != RUNS
            or not 0 < ref["dps"] < math.inf
        ):
            raise ValueError(key)
        result[key] = (float(rows[key]["dps"]), ref["dps"])
    if set(result) != expected:
        raise ValueError("incomplete independent controls")
    for spec in PROFILES:
        a, b = result[spec, 0]
        c, d = result[spec, 1]
        yield spec, a, b, 100 * (a / b - 1), c, d, 100 * (c / d - 1), 100 * (
            c / a - d / b
        )


if __name__ == "__main__":
    path = Path(__file__).parent / "tests/caster_fights"
    original = len(sys.argv) == 2 and sys.argv[1] == "h22"
    ref = json.loads(
        (path / ("reference.json" if original else "confirm.json")).read_text()
    )
    predictions = csv.DictReader(
        (path / "h22.tsv").read_text().splitlines() if original else sys.stdin,
        delimiter="\t",
    )
    print("spec Rust SimC error% Rust_no_enchant SimC_no_enchant error% delta_error_pp")
    for spec, *metrics in compare(
        predictions, ref, 510000000 if original else 710000000
    ):
        print(spec, *[f"{x:.4f}" for x in metrics])
