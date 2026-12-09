"""Measure physical retaliation and mitigation independently from personal DPS."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import subprocess

from calibrate import digest
from market_jobs import demos, import_request
from native_regen import REVISIONS
from player_gear import PlayerGear
from variants import MarketCatalog
from verify_defensive_gear import EFFECTS
from verify_dev_gear import require
from verify_utility import primary


def observe(binary, q):
    out = subprocess.run([binary],input=json.dumps(q)+"\n",text=True,capture_output=True,check=True,timeout=120)
    scores = json.loads(out.stdout)["scores"]
    require(len(scores)==750 and min(scores)>0,"Incomplete defensive samples")
    return dict(scores=digest(scores), **json.loads(out.stderr))


def validate(spec, ident, mode, full, stripped):
    require(not stripped["damage"] and not any(r["mana"] or r["procs"] for r in (full,stripped)),
            "Unexpected control effect")
    if mode=="none":
        require(full["enemyDamage"]==stripped["enemyDamage"]==0, "Unexpected incoming swing")
        if spec=="paladin-retribution" and ident==18351:
            # Self-damage is mitigated even with no attacking target. Exclude this placement.
            require(0 < full["taken"] < stripped["taken"] and full==stripped | {"taken":full["taken"]},
                    "Changed paladin self-damage control")
        else:
            require(full==stripped,"Effect without enemy attack")
        return
    require(min(full["enemyDamage"],stripped["enemyDamage"])>0,"No enemy attacks")
    physical = mode=="physical"
    if ident==11669 and physical:
        require(full["damage"].get("15438",0)>0,"No Thorns damage")
    else:
        require(not full["damage"],"Unexpected retaliation")
    if ident==11810 or (ident==13955 and physical) or (ident==18351 and not physical):
        require(full["enemyDamage"]<stripped["enemyDamage"],"Mitigation missing")
    if ident in (11669,13955) and not physical:
        require(full==stripped,"Unexpected fire interaction")


def measure(database, reference, output):
    catalog = MarketCatalog.load(database)
    require((reference/"WOWSIMS-REVISION").read_text().strip()==REVISIONS["reference"],"Different engine")
    rows = []
    for spec in ("paladin-retribution","warrior-fury"):
        player = PlayerGear(import_request(demos()[spec]), catalog)
        for ident in EFFECTS:
            index = max(player.eligible_slots(catalog.items[ident]))
            for mode in ("none","physical","fire"):
                q = primary(player,index,ident)
                q["simOptions"]["iterations"] = 750
                if mode!="none":
                    q["raid"]["tanks"] = [dict(type="Player",index=0)]
                    q["encounter"]["targets"][0].update(minBaseDamage=90,swingSpeed=2,
                                                        spellSchool=2 if mode=="fire" else 0)
                clone = deepcopy(q)
                clone["raid"]["parties"][0]["players"][0]["equipment"]["items"][index]["id"] += 82000000
                full, stripped = [observe(reference/"score-defense", v) for v in (q,clone)]
                print(spec,ident,mode,full["enemyDamage"]-stripped["enemyDamage"],flush=True)
                validate(spec,ident,mode,full,stripped)
                rows.append(dict(spec=spec,id=ident,index=index,mode=mode,request=digest(q),
                                 full=full,stripped=stripped))
                output.with_suffix(".partial").write_text(json.dumps(rows,indent=2)+"\n")
    output.with_suffix(".partial").replace(output)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database","reference","output"):
        parser.add_argument("--"+key,type=Path,required=True)
    measure(**vars(parser.parse_args()))
