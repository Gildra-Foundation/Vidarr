"""Cross-check every allowed and rejected combination against the real catalog."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from auctions import Buyouts, with_gear
from loot_sources import add_drops, locations
from native_loot import compare
from calibrate import digest
from native_hand_controls import bind, checked_row, PLACEMENT_SLOTS, RANGED_TABLE, RANGED_HASH, read_table
from variants import MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls
from verify_native_hands import candidates


def replay(database,bundle):
    catalog = MarketCatalog.load(database)
    profiles = dict(controls(bundle,catalog))
    rows = []
    for spec,i,*_ in read_table(RANGED_TABLE,RANGED_HASH)["rows"]:
        player = profiles[spec][-1]
        book = Buyouts([])
        add_drops(book,list(locations()),player.faction)
        out = compare(bundle,spec,player,book,[dict(slot="Ranged",item=dict(id=i))],empty=True)
        require(out["changes"]=={"ranged":i} and out["emptySlots"]==["ranged"],"Different native placement")
        rows.append(dict(spec=spec,id=i,result=out))
    return rows


def verify(database,bundle):
    catalog = MarketCatalog.load(database)
    domain = [i for i in candidates(catalog) if catalog.items[i].get("rangedWeaponType") in (4,5)]
    expected = {(spec,i,"ranged"):(item,row,trial,result) for spec,i,item,row,trial,result in
                read_table(RANGED_TABLE,RANGED_HASH)["rows"]}
    require(len(domain)==19 and len(expected)==40,"Incorrect ranged domain")
    accepted, refused, mutations = [], [], 0
    before = digest([catalog.items[i] for i in domain])
    for spec,(engine,profile,gear,player) in controls(bundle,catalog):
        if spec.endswith("-orc-control"):
            continue
        profile.update(seed=3241701,duration=120,iterations=750)
        for i in sorted(domain):
            for wire,slot in PLACEMENT_SLOTS.items():
                key = spec,i,slot
                swap = dict(slot=wire,item={"id":i})
                try:
                    _,_,_,table = bind(spec,engine,profile,gear,player,None,[swap])
                except ValueError as exc:
                    require(key not in expected,"Measured placement rejected")
                    refused.append([*key,str(exc)])
                    continue
                require(key in expected and 16 in player.eligible_slots(catalog.items[i]),"Unexpected placement")
                item_hash,row_hash,trial_hash,result_hash = expected[key]
                row = checked_row(table,catalog,engine,spec,slot,i,i)
                trial = with_gear(engine,profile,gear | {slot:i})
                require(digest(catalog.items[i])==item_hash and digest(row)==row_hash and
                        digest(trial)==trial_hash==table["rangedTrial"] and result_hash==table["rangedResult"],
                        "Control differs from measured trial")
                accepted.append([*key,row_hash])
                changed = deepcopy(catalog.items[i])
                changed["weaponSpeed"] += 0.1
                for source,actor,alias,target in ((MarketCatalog([changed],[]),engine,i,None),
                                                   (catalog,"paladin",i,None),(catalog,engine,i+1,None),
                                                   (catalog,engine,i,1)):
                    try:
                        checked_row(table,source,actor,spec,slot,i,alias,target=target)
                    except ValueError:
                        mutations += 1
                    else:
                        raise ValueError("Changed placement accepted")
    require(len(accepted)==40 and len(refused)==473 and mutations==160 and
            digest([catalog.items[i] for i in domain])==before, "Incomplete scope or catalog mutation")
    return dict(accepted=accepted,refused=refused,mutations=mutations)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database","bundle"):
        parser.add_argument("--"+key,type=Path,required=True)
    parser.add_argument("--replay",action="store_true")
    args = parser.parse_args()
    action = replay if args.replay else verify
    print(json.dumps(action(args.database,args.bundle),indent=2))
