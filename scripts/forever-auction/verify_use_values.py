"""Reconcile five level-60 spell records with their dungeon tooltips, independently of activation."""
import argparse
from hashlib import sha256
from html import unescape
import json
from pathlib import Path
import re

from verify_dev_gear import require

ITEMS = {
    3456: ("scarlet-monastery",9515,"tracking hound that will protect you for 3 min"),
    9492: ("gnomeregan",11826,"189 to 209 Nature damage"),
    11808: ("blackrock-depths",17447,"59 to 99 health into mana every 1 sec for 10 sec"),
    13353: ("stratholme",17490,"Skeleton that will protect you for 1 min"),
    13382: ("stratholme",6251,"85 to 139 Holy damage"),
}


def verify(rows, pages):
    def effect(spell):
        only, = rows[str(spell)]["effects"]
        return only

    def bounds(spell):
        e = effect(spell)
        return e["min60"],e["mean60"],e["max60"]

    for i,creature,duration in ((9515,6867,180000),(17490,11200,60000),(6251,11199,10000)):
        summon, = [e for e in rows[str(i)]["effects"] if e["type"]=="E_SUMMON"]
        require(summon["misc"]==creature and rows[str(i)]["durationMs"]==duration, "Changed summon")
    require(rows["6251"]["refs"]==[17501] and bounds(17501)==(85,112,139)
            and rows["17501"]["castTimeMs"]==1000, "Changed cannon")
    require(rows["11826"]["durationMs"]==3000 and rows["11826"]["refs"]==[11828,11841]
            and [e["trigger"] for e in rows["11826"]["effects"]]==[0,11841]
            and bounds(11828)==(189,199,209) and effect(11828)["baseLevel"]==0 and effect(11828)["cap"]==37
            and bounds(11841)==(5,5,5) and rows["11841"]["durationMs"]==300000, "Changed lightning")
    ticks = rows["17447"]["effects"]
    require(rows["17447"]["durationMs"]==10000 and [r["aura"] for r in ticks]==
            ["A_PERIODIC_ENERGIZE","A_PERIODIC_DAMAGE"] and
            all((r["periodMs"],r["min60"],r["mean60"],r["max60"])==(1000,59,79,99) for r in ticks),
            "Changed health transfer")
    result = {}
    for i,(zone,spell,phrase) in ITEMS.items():
        raw = (pages/(zone+".html")).read_bytes()
        doc = raw.decode()
        start = doc.index(f'id="tip-{i}"')
        text = " ".join(unescape(re.sub("<[^>]+>"," ",doc[start:doc.index("</li>",start)])).split())
        require(phrase in text and "Use:" in text, "Changed tooltip")
        result[i]=dict(zone=zone,spell=spell,pageSha256=sha256(raw).hexdigest())
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rows",type=Path)
    parser.add_argument("pages",type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(json.loads(args.rows.read_bytes()),args.pages),indent=2))
