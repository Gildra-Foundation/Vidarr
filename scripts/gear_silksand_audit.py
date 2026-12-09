"""Reconcile Zul'Farrak source, individual simulations, guest isolation and localized UI."""
import argparse
from itertools import product
from pathlib import Path

from gear_justice_audit import NEW as OLD
from gear_regen_audit import pinned, read, require
from gear_utility_audit import coverage

NEW = "e255bfea7b0121d3943b1a35573c6733a78dc43e"
PREVIOUS = (
    ("forever-coverage", "a192517b7dc28c8ba99faa4ac59729189da5393af3fe6a71023fff180ce6bedf"),
    ("remaining", "1c3c436f33af1610fe5c626ecae6aa515b08978d69aca807c23a3f38b1adb4de"),
)
FILES = {
    "table": "f38fd8587741b2099093084462aae273c5ea03529f439520ff326aa3e2d8b9af",
    "reference": "e360d356090e54287f9314f52d2146c2f194bea4f7b0d95a41f02db49e248ed6",
    "preview": "d584da92c0652ae649ede114185f48a6b47e3f651339dc0a7f22a88c9386d950",
}
SPECS = ("mage-fire", "rogue-combat", "warlock-destruction", "warrior-fury")


def audit(root, write=False):
    for name, sha in FILES.items():
        pinned(root/(name+".json"), sha)
    for phase in ("before", "after", "final"):
        snap = read(root, "smoke-"+phase)
        require(snap["origin"] == "https://dev.wowarcana.com" and snap["webImage"] == "wowarcana-dev-web:a4722d640"
                and snap["foreverWorker"] == (OLD if phase == "before" else NEW)
                and snap["unverifiedRaidRequest"] == 400 and snap["guestSaved"] == 0
                and all(snap[k] == "healthy" for k in ("web","edge","api","simulation","postgres","forever-market")),
                "Different DEV release")
    require("--- PASS: TestSilksandStar (" in (root/"go.log").read_text(), "Missing WoWSims test")
    preview, reference = read(root, "preview"), read(root, "reference")
    require(preview == read(root, "replay") and set(preview) == set(reference) == set(SPECS),
            "Different secondary replay")
    for spec in SPECS:
        old, current = [read(root, phase+"/"+spec) for phase in ("before", "after")]
        ref = reference[spec]
        trials, winner = ref["trials"], current["bestDps"]
        change = {"native": preview[spec]} if spec == "mage-fire" else {}
        require(old["revision"] == OLD and current == old | change | {"revision": NEW}
                and current["source"] == "loot" and current["mode"] == "full" and current["domainExhausted"]
                and current["locations"] == ["zul-farrak"] and current["slots"] == [15]
                and current["engineRevision"] == read(root,"table")["reference"]
                and current["scored"] == len(trials)+1 and current["simulationFights"] == current["scored"]*750
                and abs(current["baselineDps"]-ref["dps"]) < 1e-8, "Unexpected primary search")
        valid = [i for i, t in trials.items() if t["dpsPerUnit"] > 1.96*t["standardError"]]
        if not valid:
            require(spec == "warlock-destruction" and winner["gain"] == 0 and not winner["changes"]
                    and "native" not in current, "Spurious upgrade")
            continue
        top = max(valid, key=lambda i: trials[i]["dps"])
        swap, = winner["changes"]
        require(swap["item"] == {"id": int(top)} and swap["oldItem"] == {} and swap["slot"] == "OffHand"
                and swap["acquisition"] == "loot" and not winner["lots"]
                and abs(winner["dps"]-trials[top]["dps"]) < 1e-8
                and abs(winner["gain"]-trials[top]["dpsPerUnit"]) < 1e-8
                and abs(winner["gainStandardError"]-trials[top]["standardError"]) < 1e-8, "Different best drop")
        if spec == "mage-fire":
            require(top == "15964" and old["native"] == {"unsupported": True} and
                    [s["npcId"] for s in swap["sources"]] == [7272], "Incorrect held item source")
    job, = read(root, "ui/forever-silksand-dev")
    require(job["foreignGuestHTTP"] == 404 and all(job[k] == v for k,v in read(root,"after/mage-fire").items()),
            "Different DEV browser result")
    require(len(job["rows"]) == 4 and {(r["lang"],r["width"]) for r in job["rows"]} ==
            set(product(("en","ru"),(390,1440))), "Missing viewport")
    for r in job["rows"]:
        shot = root/"ui"/f'forever-silksand-held-{r["lang"]}-{r["width"]}.png'
        require(not r["errors"] and not r["overflow"] and not r["clipped"] and "DPS · Δ" in r["line"]
                and r["profileCaveat"] and r["profileLabel"] and
                r["bosses"] == ["Тека Мученик" if r["lang"] == "ru" else "Theka the Martyr"]
                and shot.read_bytes().startswith(b"\x89PNG") and shot.stat().st_size > 10000, "Invalid UI evidence")
    coverage(root, {15964: [spec+" / off_hand / предмет в левой руке" for spec in SPECS]},
             write, items=752, placements=1898, previous=PREVIOUS)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    audit(args.root, args.write)
    print("PASS")
