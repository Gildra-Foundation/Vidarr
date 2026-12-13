"""Pack only complete, matched WoWSims and ForeverSims skill measurements."""
import argparse
import hashlib
import json
from pathlib import Path

from native_justice import PATCH
from native_regen import REVISIONS
from native_skills import ITEMS, SKILLS
from native_utility import ENCOUNTER
from verify_dev_gear import require
from verify_skill_native import PRIMARY


def pack(primary,folder,output):
    require(hashlib.sha256(primary.read_bytes()).hexdigest()==PRIMARY,"Changed WoWSims inputs")
    rows = []
    for source in json.loads(primary.read_bytes())["rows"]:
        spec,ident,slot = (source[k] for k in ("spec","id","slot"))
        record = json.loads((folder/f"{spec}-{ident}-{slot}.json").read_bytes())
        require(all(record[k]==source[k] for k in ("spec","id","slot","item"))
                and record["primaryDelta"]==source["dpsPerUnit"] and record["starts"]==750
                and record["direct"]==record["restored"],"Different measurement")
        if ident in SKILLS and spec!="paladin-retribution":
            expected = None
            if ident==280068:
                expected = "main" if slot=="main_hand" else "off"
            if ident==18505:
                expected = {"hunter-marksmanship":"main","warrior-fury":"off"}.get(spec)
            for key in ("main","off","ranged"):
                require(record["skill"][key]-record["withoutSkill"][key]==int(key==expected),
                        "Skill applied to the wrong hand")
        rows.append([spec,ident,slot,record["item"],record["trial"],record["row"],record["direct"]])
    require(len(rows)==len({tuple(x[:3]) for x in rows})==37 and {r[1] for r in rows}==ITEMS,
            "Incomplete skill measurements")
    data = dict(**REVISIONS,encounter=ENCOUNTER,patch=PATCH,primary=PRIMARY,rows=sorted(rows))
    output.write_text(json.dumps(data,separators=(",",":"))+"\n")
    print(hashlib.sha256(output.read_bytes()).hexdigest())


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("primary","folder","output"):
        parser.add_argument("--"+name,type=Path,required=True)
    pack(**vars(parser.parse_args()))
