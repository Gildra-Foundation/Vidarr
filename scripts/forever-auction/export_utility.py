"""Build the runtime allowlist from matched DPS controls and reviewed spell metadata."""
import argparse
import hashlib
import json
from pathlib import Path

from market_jobs import demos
from native_regen import REVISIONS
from native_utility import ADDITIONAL, ENCOUNTER, SPELLS
from verify_dev_gear import require

REVIEW = "ab76a017d5129841da700f4f824a4e41deebd7764b82ad543c4c41853fd2cebe"


# "other" is not a class of passive effects. Require these exact rows
# in the pinned audit in addition to the item, spell and registry checks.
ADDITIONAL_AURAS = {
    5192: [("A_ADD_PCT_MODIFIER", 1)],
    6321: [("A_MOD_SPEED_ALWAYS", 2)],
    6323: [("A_MOD_HEALTH_REGEN_IN_COMBAT", 4)],
    6693: [("A_MOD_SPEED_ALWAYS", 3)],
    13505: [("A_PERIODIC_HEAL", 60), ("A_MOD_INCREASE_SPEED", 8)],
    18463: [("A_ADD_PCT_MODIFIER", 2)],
    273824: [("A_MOD_SKILL", 4)],
    273842: [("A_MOD_THREAT", 1)],
}


def passive(ident, effect, group):
    if effect["onUse"] or not effect["rows"]:
        return False
    if ident in ADDITIONAL:
        kind = "E_APPLY_AREA_AURA_PARTY" if ident==6323 else "E_APPLY_AURA"
        return (group=="other" and effect["id"]==ADDITIONAL[ident] and
                effect["rows"]==[dict(type=kind,aura=k,points=v) for k,v in ADDITIONAL_AURAS[ident]])
    return (group in ("mechanic-aura","movement-or-stealth") and
            all(r["type"]=="E_APPLY_AURA" for r in effect["rows"]))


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
                passive(item["id"],effect,item["group"]),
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
    require(not keys.intersection(excluded) and len(keys)==189 and len(excluded)==36 and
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
