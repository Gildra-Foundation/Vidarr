"""Export only fully measured spell piercing trials for the pinned simulator pair."""
import argparse
from collections import Counter
import json
from pathlib import Path

from native_regen import REVISIONS
from verify_dev_gear import require

COUNTS = {"druid-balance":15, "hunter-marksmanship":19, "mage-fire":15, "priest-shadow":15,
          "rogue-combat":15, "shaman-elemental":19, "warlock-destruction":15, "warrior-fury":19}


def export(reports,paladin):
    keys, rows = set(), []
    for report in reports:
        require(all(report.get(k)==v for k,v in REVISIONS.items()),"Wrong piercing engine or database")
        for r in report["rows"]:
            key = r["spec"],r["id"],r["slot"]
            require(key not in keys and r["probe"]==r["result"],"Duplicate or inconsistent measurement")
            keys.add(key)
            points = r["points"]
            active = points>=6
            counts = r["counts"]
            require(type(points) is int and 1<=points<=8 and counts["points"]==points and
                    (not active or r["spec"]=="mage-fire") and
                    all(type(n) is int and (n>0 if active else n==0)
                        for n in [*counts["rolls"],counts["skipped"]]) and len(counts["rolls"])==3 and
                    (r["slot"]!="ranged" or r["attempts"]==0) and
                    (0<r["changed"]<=750 and r["delta"]>0 if active else r["changed"]==r["delta"]==0),
                    "Inconsistent piercing response")
            rows.append([*key,r["item"],r["trial"],r["row"],r["result"]])
    rejected = [r for report in reports for r in report["rejected"]]
    require(len(rejected)==len({tuple(r[:3]) for r in rejected})==24
            and all(tuple(r[:3]) not in keys for r in rejected) and
            Counter(k[0] for k in keys)==COUNTS and len({k[1] for k in keys})==19,
            "Incomplete piercing domain")
    require(all(paladin.get(k)==v for k,v in REVISIONS.items()),"Different dedicated engine")
    expected = {tuple(r[:3]) for r in rejected if r[3]=="dedicated" and r[1]!=18695}
    require(len(expected)==17 and len(paladin["rows"])==17,"Wrong dedicated domain")
    for r in paladin["rows"]:
        key = r["spec"],r["id"],r["slot"]
        require(key in expected and key[0]=="paladin-retribution" and 1<=r["points"]<=5
                and r["full"]==r["minus"] and r["result"]==r["probe"],"Changed dedicated control")
        expected.remove(key)
        rows.append([*key,r["item"],r["trial"],r["row"],r["result"]])
    return dict(**REVISIONS,rows=sorted(rows))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports",type=Path,nargs="+")
    parser.add_argument("--paladin",type=Path,required=True)
    args = parser.parse_args()
    print(json.dumps(export([json.loads(f.read_bytes()) for f in args.reports],json.loads(args.paladin.read_bytes())),
                     separators=(",",":")))
