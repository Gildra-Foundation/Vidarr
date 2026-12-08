"""Generate or check the allowed placements from independent full combat replays."""
import argparse
import json
import math
from pathlib import Path
import re

from inventory import FOREVERSIMS, WOWSIMS
from mob_placements import checksum, FILE
from native_loot import NATIVE_SLOTS, passive_row
from variants import CATALOG_SHA256, MarketCatalog
from verify_dev_gear import require
from verify_mob_effects import candidates
from verify_native_drops import controls


def domain(catalog,native,reference,probe):
    require(reference["reference"]==WOWSIMS and probe["native"]==FOREVERSIMS and
            all(r["catalog"]==CATALOG_SHA256 and r["iterations"]==750 and r["seed"]==3241701
                for r in (reference,probe)),"Different control versions")
    profiles=dict(controls(native,catalog))
    expected={}
    items={}
    for ident,routes in candidates(catalog):
        item=catalog.items[ident]
        items[str(ident)]=checksum(item)
        for spec,(_,_,_,player) in profiles.items():
            if not spec.endswith("-orc-control"):
                for index in player.eligible_slots(item):
                    expected[spec,ident,NATIVE_SLOTS[index]]=routes
    require(len(expected)==len(reference["rows"])==66 and len(items)==11 and len(probe["rows"])==132,
            "Incomplete placements")
    def key(r):
        return r["spec"],r["id"],r["slot"]
    native_rows={(*key(r),r["creature"]):r for r in probe["rows"]}
    reference_rows={key(r):r for r in reference["rows"]}
    require(len(native_rows)==132 and reference_rows.keys()==expected.keys(),"Ambiguous or missing rows")
    placements=[]
    for k,routes in expected.items():
        row=reference_rows[k]
        item=catalog.items[row["id"]]
        effect,=item["scalingOptions"]["0"]["mobTypeStats"]
        creature,=item["mobTypes"]
        require(row["routes"]==routes and row["creature"]==creature and row["bonus"]==effect["stats"]
                and row["inactive"]==row["disabled"] and 0<=row["different"]<=750
                and all(re.fullmatch("[0-9a-f]{64}",row[field]) for field in
                        ("inactive","disabled","active","removed","restored"))
                and (row["active"]==row["restored"])==(row["different"]==0)
                and math.isfinite(row["gain"]) and 0<=row["error"]<math.inf,"Invalid reference proof")
        for target in (3,creature):
            p=native_rows[(*k,target)]
            require(p["routes"]==routes and p["active"] is (target==creature) and p["direct"]==p["probe"]
                    and re.fullmatch("[0-9a-f]{64}",p["direct"]) and 0<p["dps"]<math.inf,"Invalid native proof")
            if target==3 or row["different"]==0:
                placements.append([*k,target])
    return dict(catalog=CATALOG_SHA256,reference=WOWSIMS,native=FOREVERSIMS,
                items=items,placements=sorted(placements))


def verify(database,native,reports,output):
    catalog=MarketCatalog.load(database)
    reference=json.loads((reports/"forever-mob-reference.json").read_bytes())
    probe=json.loads((reports/"forever-mob-native.json").read_bytes())
    data=domain(catalog,native,reference,probe)
    if output:
        output.write_text(json.dumps(data,indent=2)+"\n")
    else:
        require(json.loads(FILE.read_bytes())==data,"Different admission table")
        for r in probe["rows"]:
            spec,ident,slot,target=(r[k] for k in ("spec","id","slot","creature"))
            allowed=[spec,ident,slot,target] in data["placements"]
            try:
                row=passive_row(catalog,ident,"paladin" if spec=="paladin-retribution" else "spec",
                                spec=spec,slot=slot,target=target)
            except ValueError as exc:
                if allowed or str(exc)!="Unverified creature placement":
                    raise
            else:
                require(allowed and row["stats"]==r["stats"],"Unexpected conversion")
    print(checksum(data),len(data["placements"]),"verified",len(probe["rows"])-len(data["placements"]),"excluded")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for flag in ("native","database","reports"):
        parser.add_argument("--"+flag,type=Path,required=True)
    parser.add_argument("--output",type=Path)
    verify(**vars(parser.parse_args()))
