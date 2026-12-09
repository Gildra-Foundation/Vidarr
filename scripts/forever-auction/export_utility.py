"""Build the runtime allowlist from matched DPS controls and reviewed spell metadata."""
import argparse
import hashlib
import json
from pathlib import Path

from market_jobs import demos
from native_regen import REVISIONS
from native_utility import ENCOUNTER, SPELLS
from verify_dev_gear import require

REVIEW = "ab76a017d5129841da700f4f824a4e41deebd7764b82ad543c4c41853fd2cebe"


def reviewed(raw):
    require(hashlib.sha256(raw).hexdigest()==REVIEW,"Different effect audit")
    doc = json.loads(raw)
    require(doc["revision"]==REVISIONS["reference"] and doc["catalog"]==REVISIONS["catalog"],"Wrong revisions")
    found = {}
    for item in doc["items"]:
        if item["id"] not in SPELLS:
            continue
        effect, = item["effects"]
        require(item["registry"]=="Обработчик не зарегистрирован" and
                item["group"] in ("mechanic-aura","movement-or-stealth") and not effect["onUse"]
                and effect["rows"] and all(r["type"]=="E_APPLY_AURA" for r in effect["rows"]),
                "Unverified effect category")
        found[item["id"]] = effect["id"]
    require(found==SPELLS,"Unexpected utility effects")


def export(reports):
    keys, excluded, rows = set(),set(),[]
    for report in reports:
        require(all(report.get(k)==v for k,v in (REVISIONS | {"encounter":ENCOUNTER}).items()),
                "Different build or encounter")
        for r in report["rows"]:
            key = r["spec"],r["id"],r["slot"]
            require(key not in keys and r["spell"]==SPELLS.get(r["id"]) and
                    r["samples"]==96 and r["nativeSamples"]==750 and r["primary"]==r["stripped"]
                    and r["direct"]==r["probe"] and min(r["primaryDps"],r["nativeDps"])>0,
                    "Unverified utility samples")
            keys.add(key)
            rows.append([*key,r["item"],r["trial"],r["row"],r["direct"]])
        for spec,ident,slot,reason in report["skipped"]:
            require(reason and (spec,ident,slot) not in excluded, "Ambiguous exclusion")
            excluded.add((spec,ident,slot))
    require(not keys.intersection(excluded) and len(keys)==122 and len(excluded)==30 and
            {s for s,_,_ in keys}==set(demos()) and {i for _,i,_ in keys}==set(SPELLS),
            "Incomplete utility control population")
    return dict(**REVISIONS,encounter=ENCOUNTER,rows=sorted(rows))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--effects",type=Path,required=True)
    parser.add_argument("reports",type=Path,nargs="+")
    args = parser.parse_args()
    reviewed(args.effects.read_bytes())
    print(json.dumps(export([json.loads(f.read_bytes()) for f in args.reports]),separators=(",",":")))
