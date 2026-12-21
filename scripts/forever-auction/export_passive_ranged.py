"""Export only slot-17 trials with no native ranged attacks and matching controls."""
import argparse
import json
from pathlib import Path

from inventory import FOREVERSIMS, WOWSIMS
from variants import CATALOG_SHA256
from verify_dev_gear import require


def export(groups):
    revisions = dict(native=FOREVERSIMS,catalog=CATALOG_SHA256,reference=WOWSIMS)
    rows, seen = [], set()
    positives = []
    for group in groups:
        require(all(group[k]==v for k,v in revisions.items()),"Different pinned revision")
        require(set(group["refused"])=={"13534","5198","274292","274425"},"Missing exclusion")
        if group["hunter"]:
            positives.append(group["hunter"])
        for r in group["rows"]:
            key = r["spec"],r["id"]
            require(key not in seen and key[0] in ("mage-fire","priest-shadow","warlock-destruction",
                    "warrior-fury","rogue-combat"),"Unknown or duplicate placement")
            seen.add(key)
            require(r["starts"]==750 and type(r["attempts"]) is int and r["attempts"]==0 and
                    r["direct"]==r["probe"]==r["passive"],"Ranged effect cannot be excluded")
            if r["id"]==274160:
                a = r["reference"]
                require(a["minusBonusScores"]==a["minusOrdinaryScores"] and
                        a["nativeDelta"]>0 and abs(a["ordinary"]-a["nativeDelta"])<1e-8 and
                        abs(a["bonus"]-a["nativeDelta"])<1e-8,"Unverified bonus armor")
            rows.append([*key, r["item"], r["row"], r["trial"], r["direct"]])
    require(len(positives)==1 and positives[0]["attempts"]>=750 and positives[0]["starts"]==750
            and positives[0]["direct"]!=positives[0]["reduced"],"Missing active control")
    require(len(rows)==40 and len({r[1] for r in rows})==15 and ("rogue-combat",274160) not in seen,"Incomplete passive ranged population")
    return dict(**revisions,rows=sorted(rows))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("groups",type=Path,nargs="+")
    print(json.dumps(export([json.loads(f.read_bytes()) for f in parser.parse_args().groups]),separators=(",",":")))
