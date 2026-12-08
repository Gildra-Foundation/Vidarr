"""Offline cross-check for the two area-set engine passes and DEV controls."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re

from gear_hand_audit import digest, SCREENS


MEASURED = "a1c92bdffc3552a42999752518ef430c0e35f4f5b79a8c5b5d0a1a8d4b319a7b"
BASELINE = "cf5f128670bc2fad5247969a30cf13eb9a09b0c2c042e04957e4f2548857bacb"


def read(root, key):
    return json.loads((root/(key+".json")).read_bytes())


def placements(root):
    first, repeat = (read(root, name) for name in ("first", "repeat"))
    if digest(first) != MEASURED or digest(repeat) != MEASURED:
        raise ValueError("Unverified area-set replay")
    rows = first["rows"]
    if (len(rows) != len({(r["spec"], r["id"], r["slot"]) for r in rows})
            or len(rows) != 28 or sum(len(r["areas"]) for r in rows) != 120
            or any(r["direct"] != r["probe"] or len({a["scores"] for a in r["areas"]}) != 1
                   for r in rows)):
        raise ValueError("Incomplete control group")
    return rows


REPLAY = "5f8e2acd8a3aba678f468b02626f608b079b8fa344a04f47db1c658ca006d107"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def coverage(root, measured):
    path = root/"forever-coverage.csv"
    if hashlib.sha256(path.read_bytes()).hexdigest() != "000a19fce216a181c109113646e7e88da5a09995abd94c1f83d73bd723b965cc":
        raise ValueError("Coverage file differs from reviewed export")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        table = list(csv.reader(stream, delimiter=";"))[1:]
    require(len(table) == len({row[0] for row in table}) == 928 and
            sum(not row[5] for row in table) == 671, "Incorrect item totals")
    for ident in {r["id"] for r in measured}:
        row, = [r for r in table if int(r[0]) == ident]
        expected = sorted(f"{r['spec']} / {r['slot']} / одна часть комплекта"
                          for r in measured if r["id"] == ident)
        require(not row[5] and row[4].split(" | ") == expected and int(row[3]) == len(expected),
                "Coverage and measured placements disagree")


def audit(root):
    measured = placements(root)
    coverage(root, measured)
    require(len({r["spec"] for r in measured}) == 9, "Missing class")
    require(hashlib.sha256((root/"remaining.csv").read_bytes()).hexdigest()
            == "5b3d7f521fa8ac69acb253e6493685b7963dadae7626e9b63b16406ed3c1163a",
            "Incorrect WoWSims registry comparison")
    bonuses = read(root, "bonuses")
    require(digest(bonuses) == "44096d3166c7d806061771d4255c0571cb3c15b96a6bd227039824c10eab62b6",
            "Changed defensive control")
    for row in bonuses["rows"]:
        require(row["both"] - row["single"] - row["other"] + row["neither"] == row["isolated"]
                == row["both"] - row["afterSubtraction"], "Wrong two-piece contribution")
    preview = read(root, "preview/replay")
    require(digest(preview) == REPLAY and digest(read(root, "after/replay")) == REPLAY,
            "Direct replay changed")
    old, new = (read(root, "smoke-"+phase) for phase in ("before", "after"))
    for smoke in (old, new):
        require(smoke["origin"] == "https://dev.wowarcana.com" and smoke["unverifiedRaidRequest"] in (400, 422)
                and all(smoke[k] == "healthy" for k in ("web", "simulation", "api", "postgres", "edge", "forever-market")),
                "Incorrect environment or service state")
    worker = new["foreverWorker"]
    require(re.fullmatch("[0-9a-f]{40}", worker) and worker != old["foreverWorker"]
            and old["webImage"] == new["webImage"] and old["simulationImage"] == new["simulationImage"],
            "Unexpected DEV release")
    baseline = {r["case"]: read(root, "before/"+r["case"]) for r in preview}
    require(digest(baseline) == BASELINE, "Changed DEV baseline")
    updated = {}
    for trial in preview:
        key = trial["case"]
        prior = baseline[key]
        live = updated[key] = read(root, "after/"+key)
        require(prior["revision"] == old["foreverWorker"]
                and prior["native"] == {"unsupported": True}, "Wrong prior release")
        require({k: v for k, v in live.items() if k != "setEffects"} ==
                prior | {"revision": worker, "native": trial["native"]}, "Primary or secondary result changed")
        require(live.get("setEffects") == ({"bestDps": trial["effect"]} if trial["effect"] else None)
                and bool(trial["effect"]) == key.endswith("-pair")
                and abs(live["bestDps"]["gain"] - trial["gain"]) < 1e-8, "Set decision changed")
    ui = read(root, "ui/forever-area-sets-dev")
    require(len(ui) == 2, "Missing paired browser search")
    for result, state in zip(ui, ("single", "pair"), strict=True):
        job = updated["275006" + ("-pair" if state == "pair" else "")]
        require(result["spec"] == "warrior-fury" and result["foreignGuestHTTP"] == 404
                and result["companion"] == (275005 if state == "pair" else None)
                and {k: v for k, v in result.items() if k not in ("spec", "companion", "rows", "foreignGuestHTTP")} == job, "Inconsistent DEV browser response")
        views = result["rows"]
        require(len(views) == 4 and {(v["lang"], v["width"]) for v in views} == SCREENS, "Missing viewport")
        for view in views:
            name = f"forever-area-sets-{state}-{view['lang']}-{view['width']}.png"
            require((root/"ui"/name).read_bytes().startswith(b"\x89PNG\r\n\x1a\n"), "Missing screenshot")
            require(view["errors"] == [] and view["overflow"] == 0 and view["clipped"] is False
                    and view["matrix"][0] == ["2", "2"] and view["matrix"][1][0] == view["matrix"][1][1]
                    and (("Krol'dok Battlegear ×2" in " ".join(view.get("setLines", []))) == (state == "pair"))
                    and (("750" in view.get("profileLabel", "")) == (state == "single"))
                    and view["bosses"] == ["Nar'gurk"]
                    and ("DPS · Δ" in view["line"]) == (state == "single")
                    and bool(view.get("setLines")) == (state == "pair"), "Wrong set or native details")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    audit(parser.parse_args().folder)
    print("PASS 28 placements, 120 reference cases, 8 before and after searches, 8 browser views")
