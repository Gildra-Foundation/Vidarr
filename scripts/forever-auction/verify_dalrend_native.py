"""Measure both single drops and all three ways to complete Dal'Rend's Arms."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from auctions import EquipLimits, with_gear
from calibrate import digest, paired, Scorer, SLOTS
from native_loot import catalog_data, engine_id
from native_regen import REVISIONS
from variants import MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls, neutral_data
from verify_native_hands import candidates, check_state

MAIN, OFF = 12940, 12939
SLOTS_BY_ID = {MAIN:"main_hand", OFF:"off_hand"}
CLASSES = {"warrior-fury", "rogue-combat", "hunter-marksmanship", "paladin-retribution",
           "mage-fire", "warlock-destruction"}


def record(item, engine):
    main = item["id"] == MAIN
    stats = {"strength":4, "meleeCrit":1.0, "spellCrit":1.0} if main else {"armor":100, "defense":7.0}
    if main and engine == "spec":
        stats["rangedCrit"] = 1.0
    return dict(id=engine_id(engine,item["id"]), name=item["name"], stats=stats, effects=[],
                equipSlots=[SLOTS_BY_ID[item["id"]]], slot="Main Hand" if main else "Off Hand",
                subclass="Sword", weaponDamageMin=81 if main else 52, weaponDamageMax=151 if main else 97,
                weaponSpeed=2.8 if main else 1.8)


def measure(bundle, diagnostic, database, bonus, report):
    proof = json.loads(bonus.read_bytes())
    require(proof["catalog"] == REVISIONS["catalog"] and proof["reference"] == REVISIONS["reference"]
            and proof["spell"] == 14056 and proof["setId"] == 41, "Wrong primary controls")
    catalog = MarketCatalog.load(database)
    routes = candidates(catalog)
    items = {i:catalog.items[i] for i in SLOTS_BY_ID}
    require(all(routes[i] == [["blackrock-spire",10429,True]] for i in items), "Unexpected source")
    rows = []
    for spec,(engine,profile,original,player) in controls(bundle,catalog):
        if spec not in CLASSES:
            continue
        profile.update(seed=3241701, iterations=750, duration=120)
        cases = [((),(MAIN,))]
        if spec in proof["rows"]:
            primary = proof["rows"][spec]
            require(primary["minus"] == primary["disabled"] != primary["enabled"], "Invalid set control")
            if primary["armor"] == [100,100]:
                require(spec == "warrior-fury", "Recheck armor")
                cases.extend([((),(OFF,)),((),(MAIN,OFF)),((MAIN,),(OFF,)),((OFF,),(MAIN,))])
        for held,changed in cases:
            ids = set(held+changed)
            equipped = {i:record(items[i],engine) for i in sorted(ids)}
            before = original | {SLOTS_BY_ID[i]:i for i in held}
            after = before | {SLOTS_BY_ID[i]:i for i in changed}
            for gear in (before,after):
                require(EquipLimits(catalog.items).valid(gear), "Incompatible placement")
            for i in ids:
                require(list(SLOTS).index(SLOTS_BY_ID[i]) in player.eligible_slots(items[i]), "Illegal class")
            a = with_gear(engine,profile,before)
            b = with_gear(engine,profile,before | {SLOTS_BY_ID[i]:equipped[i]["id"] for i in changed})
            # The shared native engine adds item attack power to both power fields.
            # Put the two-piece bonus only on a newly equipped item.
            bonus_id = changed[-1]
            listed = deepcopy(equipped)
            if len(ids) == 2:
                listed[bonus_id]["stats"]["attackPower"] = 50
            with (catalog_data(bundle,engine,ids,list(listed.values())) as data,
                  Scorer(bundle,data) as direct, Scorer(diagnostic,data) as inspect):
                start, end = direct.score(engine,a), direct.score(engine,b)
                for i in ids:
                    observed = inspect.score(engine,b)
                    require(observed.pop("starts") == (750 if engine=="spec" else 0) and
                            len(observed["scores"]) == 750, "Wrong engine or missing encounters")
                    observed.pop("attempts")
                    gear = before | {SLOTS_BY_ID[j]:listed[j]["id"] for j in changed}
                    check_state(engine,gear,SLOTS_BY_ID[i],listed[i],items[i],end,observed)
                    with neutral_data(data,{listed[i]["id"]}) as zero, Scorer(bundle,zero) as probe:
                        slot = SLOTS_BY_ID[i]
                        key = slot if engine=="paladin" else SLOTS[slot]
                        restored = probe.score(engine,b,dict(slot=key,changes=listed[i]["stats"]))
                        require(restored==end,"Different individual item samples")
                require(len(end["scores"])==750 and min(end["scores"])>0, "Invalid native samples")
            without = None
            if len(ids)==2:
                with catalog_data(bundle,engine,ids,list(equipped.values())) as plain, Scorer(bundle,plain) as probe:
                    vanilla = probe.score(engine,b)
                    require(probe.score(engine,a)==start and vanilla!=end and probe.score(engine,b,
                            dict(slot=SLOTS[SLOTS_BY_ID[bonus_id]],stat="attackPower",amount=50))==end,
                            "Incorrect two-piece bonus")
                    without = digest(vanilla)
            row = dict(spec=spec,held=held,changed=changed,records=digest(listed),control=digest(a),
                       trial=digest(b),before=digest(start),after=digest(end),without=without,
                       **paired(start["scores"],end["scores"],1))
            rows.append(row)
            print(spec,held,changed,row["dpsPerUnit"],flush=True)
    require(len(rows)==10 and {r["spec"] for r in rows}==CLASSES,"Incomplete comparisons")
    pairs = [r for r in rows if r["without"]]
    require(len(pairs)==3 and len({r["after"] for r in pairs})==len({r["without"] for r in pairs})==1,
            "Different scores for the same equipped set")
    report.write_text(json.dumps(dict(revisions=REVISIONS, items={i:digest(v) for i,v in items.items()},
                                     primary=digest(proof),rows=rows),indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","diagnostic","bonus","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    measure(**vars(parser.parse_args()))
