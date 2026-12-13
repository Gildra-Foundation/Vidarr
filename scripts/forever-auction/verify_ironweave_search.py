"""Measure four Ironweave pools and a separate two-piece threshold on DEV."""
import argparse
import json
from pathlib import Path

from verify_armor_swaps import control
from verify_dev_gear import FIELDS, require, run

CASES = {
    "wrist": ("mage-fire",5,"blackrock-spire",3),
    "legs": ("priest-shadow",8,"scholomance",4),
    "feet": ("warlock-destruction",9,"blackrock-spire",5),
    "head": ("mage-fire",0,"blackrock-spire",3),
    "magelegs": ("mage-fire",8,"scholomance",4),
    "locklegs": ("warlock-destruction",8,"scholomance",4),
    "lost4": ("mage-fire",9,"blackrock-spire",4),
    "pair": ("mage-fire",5,"blackrock-spire",3),
}


def body(key):
    spec,index,zone,_ = CASES[key]
    profile = control(spec,index)
    if key=="lost4":
        items = profile["raid"]["parties"][0]["players"][0]["equipment"]["items"]
        for position,ident in ((0,22302),(5,22313),(8,22303),(9,22311)):
            items[position] = {"id":ident}
    if key=="pair":
        profile["raid"]["parties"][0]["players"][0]["equipment"]["items"][0] = {"id":22302}
    return dict(profile=profile,source="loot",mode="full",slots=[index],locations=[zone])


def capture(folder,cases=CASES,request=body,*,excluded=0):
    folder.mkdir(exist_ok=True,parents=True)
    for key,(_,_,_,count) in cases.items():
        job = run(request(key))
        data = {k:job[k] for k in FIELDS+("visited","domainSize","setEffects") if k in job}
        (folder/f"{key}.json").write_text(json.dumps(data,indent=2)+"\n")
        print(key,job["scored"],job["visited"],[c["item"] for c in job["bestDps"]["changes"]],
              job["bestDps"]["gain"],job.get("native",{}).get("gain"),flush=True)
        require(job["domainExhausted"] and job["visited"]==int(job["domainSize"])==count+excluded and job["scored"]==count
                and job["simulationFights"]==750*count,"Incomplete pool")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    capture(parser.parse_args().folder)
