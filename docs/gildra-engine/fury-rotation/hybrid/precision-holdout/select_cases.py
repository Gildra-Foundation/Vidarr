"""Reproduce the two close purchase and two close keep/replace challenges."""

from pathlib import Path
import csv
import gzip
import json
import sys

HERE = Path(__file__).resolve().parent
REPLAY = HERE.parent / "identity-replay/coverage"
INPUT = HERE.parent / "independent-market/inputs"
BUDGET = 12500000
PARAMS = {"plate": (66615331, 512), "control": (98126271, 4096)}


def select():
    (raw,) = REPLAY.glob("*.json.gz")
    pilot = json.loads(gzip.decompress(raw.read_bytes()))
    actors = {
        v["sha256"]: v
        for v in csv.DictReader((INPUT / "cases.csv").read_text().splitlines())
    }
    if len(actors) != 16 or len(pilot) != 224:
        raise ValueError("pilot")
    # Exclude US 1151 altogether. Choose smallest sum of unique cases in
    # either region. Ties resolve lexically by the earliest snapshot.
    sums = {}
    for v in pilot:
        a = v["audit"]
        if a["realm"] == 1151:
            continue
        key = (a["snapshot"], a["realm"])
        sums[key] = sums.get(key, 0) + v["frozen"]["unique"]
    for region in ("eu", "us"):
        chosen = min(
            (t for t in sums if t[0].startswith(region + "-")),
            key=lambda t: (sums[t], t),
        )
        options = {}
        for v in pilot:
            a = v["audit"]
            if (a["snapshot"], a["realm"]) != chosen:
                continue
            rows = v[v["summary"]["stage"]]["ranking"]
            leader, other = rows[:2]
            if (0 in (leader["index"], other["index"])) != (region == "us"):
                continue
            if region == "eu":
                group = str(v["actor"]["level"])
            else:
                group = "keep" if not leader["index"] else "replace"
            actor = actors[v["actor"]["profile_sha256"]]
            gap = (leader["dps"] - other["dps"]) / other["vs_leader"]["se_dps"]
            options.setdefault(group, []).append(
                (gap, actor["profile"], v["frozen"]["unique"])
            )
        for group in (("81", "90") if region == "eu" else ("keep", "replace")):
            gap, profile, unique = min(options[group])
            yield dict(
                region=region,
                job=f"{chosen[0]}/{chosen[1]}/{BUDGET}",
                group=group,
                profile=profile,
                pilot_se=gap,
                unique=unique,
                plate_seed=PARAMS["plate"][0],
                plate_groups=PARAMS["plate"][1],
                control_seed=PARAMS["control"][0],
                control_groups=PARAMS["control"][1],
            )


if __name__ == "__main__":
    rows = list(select())
    writer = csv.DictWriter(sys.stdout, rows[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
