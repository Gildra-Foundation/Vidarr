"""Verify why three published utility effects cannot trigger in the recorded profiles."""
import argparse
from hashlib import sha256
import json
from math import isclose
from pathlib import Path

from dungeon_evidence import item_document
from native_cast_items import RECORDS
from verify_dev_gear import require

TRAITS = {
    5198: ("cookie-s-stirring-rod", "Cooking speed by 25%", "noRangedAttacks"),
    18354: ("pimgib-s-collar", "9 mana per 5 sec to your Imp", "petFamily"),
    276743: ("fingerbreaker-stamp", "Strength by 38 while affected by a Bleed", "noIncomingBleed"),
}


def verify(pages, evidence, swaps):
    report = {}
    for i,(slug,trait,key) in TRAITS.items():
        raw = (pages/f"{i}.html").read_bytes()
        url, doc = item_document(raw.decode(),i)
        require(url == "https://azeroth.wiki/forever/items/"+slug and
                sum(trait in (line.get("l") or "") for line in doc["lines"]) == 1, "Changed tooltip")
        proof = json.loads((evidence/"events"/f"{i}.json").read_bytes())
        ref = json.loads((evidence/"batch/ref"/f"{i}.json").read_bytes())
        swap = json.loads((swaps/f"{i}.json").read_bytes())
        n = proof["native"]
        require(all(n[k] == v for k,v in RECORDS[i].items()) and n["after"] == n["restored"] == n["observed"]
                and ref["primary"] == proof["primary"] == proof["stripped"] and
                ref["item"] == n["item"] and swap["changes"] == {n["slot"]:i} and
                swap["iterations"] == n["starts"] == ref["samples"] == 750 and isclose(n["dps"],swap["dps"]),
                "Changed comparison")
        if i == 18354:
            require(swap[key]=="Succubus" and n["actions"]["Succubus - Melee"][2]>0 and
                    not any(name.startswith("Imp -") for name in n["actions"]) and
                    swap["gain"] > 1.96*swap["standardError"], "Incorrect pet")
        else:
            require(swap[key] is True and swap["gain"]==0 and proof["events"]["taken"]==0
                    and ref["ranged"]==0 and n["attempts"]==0, "Unexpected attack")
            if i == 5198:
                require(n["weak"]==n["after"], "Wand damage was used")
        report[i] = dict(url=url,sha256=sha256(raw).hexdigest(),profile=n["spec"],condition=key,
                         trial=n["trial"],gain=swap["gain"])
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("pages","evidence","swaps"):
        parser.add_argument("--"+name,type=Path,required=True)
    print(json.dumps(verify(**vars(parser.parse_args())),indent=2))
