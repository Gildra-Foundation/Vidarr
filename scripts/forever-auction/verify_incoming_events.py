"""Verify incoming damage, retaliation and resource gains without relying on DPS significance."""
import argparse
import json
from math import isfinite
from pathlib import Path
import subprocess

from calibrate import digest
from market_jobs import demos, import_request
from player_gear import PlayerGear
from variants import MarketCatalog
from verify_dev_gear import require
from verify_utility import primary


def validate(row):
    tank,shield = row["tank"],row["shield"]
    require(type(tank) is bool and type(shield) is bool and (not shield or (tank and row["id"]==276742))
            and row["id"] in (18326,276742,274651) and row["spec"] in ("paladin-retribution","warrior-fury")
            and isinstance(row["damage"],dict) and type(row["blocks"]) is type(row["procs"]) is int
            and all(type(n) in (float,int) and isfinite(n) for n in
                    [row["enemyDamage"],row["mana"],*row["damage"].values()]),"Invalid event counters")
    require((row["enemyDamage"]>0 if tank else row["enemyDamage"]==0) and
            (row["blocks"]>0 if shield else row["blocks"]==0),"Unexpected enemy damage or blocks")
    spell = "1302193" if tank and row["id"]==18326 else "1308777" if shield else None
    require((set(row["damage"])=={spell} and row["damage"][spell]>0) if spell else not row["damage"],
            "Unexpected retaliation")
    mana = tank and row["id"]==274651 and row["spec"]=="paladin-retribution"
    require((row["mana"]>0 and row["procs"]>0) if mana else row["mana"]==row["procs"]==0,
            "Unexpected Zealotry gain")


def measure(database,reference,folder):
    catalog = MarketCatalog.load(database)
    proof = json.loads((folder/"proof.json").read_bytes())
    require((reference/"WOWSIMS-REVISION").read_text().strip()==proof["reference"],"Different engine")
    incoming = json.loads((folder/"incoming.json").read_bytes())
    results = []
    for assigned,rows in ((False,proof["rows"]),(True,incoming)):
        for row in rows:
            spec,ident = row["spec"],row["id"]
            player = PlayerGear(import_request(demos()[spec]),catalog)
            index, = player.eligible_slots(catalog.items[ident])
            q = primary(player,index,ident)
            q["simOptions"]["iterations"] = 750
            if assigned:
                q["raid"]["tanks"] = [dict(type="Player",index=0)]
                q["encounter"]["targets"][0].update(minBaseDamage=10,swingSpeed=1)
                if row["shield"]:
                    q["raid"]["parties"][0]["players"][0]["equipment"]["items"][14:16] = [{"id":2244},{"id":1203}]
                require(digest(q)==row["request"],"Different incoming request")
            output = subprocess.run([reference/"score-incoming"],input=json.dumps(q)+"\n",
                                    text=True,capture_output=True,check=True)
            metrics = json.loads(output.stderr)
            samples = json.loads(output.stdout)["scores"]
            require(len(samples)==750 and digest(samples)==row["full" if assigned else "primary"],
                    "Diagnostic changed combat samples")
            results.append(dict(spec=spec,id=ident,tank=assigned,shield=row.get("shield",False),
                                scores=digest(samples),**metrics))
            validate(results[-1])
            print(spec,ident,assigned,metrics["enemyDamage"],flush=True)
    (folder/"events.json").write_text(json.dumps(results,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","reference","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    measure(**vars(parser.parse_args()))
