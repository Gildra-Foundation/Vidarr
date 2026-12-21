"""Confirm the offline audit rejects changes to captured reports in a temporary directory."""
import argparse
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from gear_highland_audit import audit,read,require

UI = "ui/forever-highland-dev"
CASES = (
    ("effects",("items",0,"group"),"verified"),
    ("a",("rows",0,"starts"),50),
    ("b",("rows",0,"direct"),"changed"),
    ("native-regen",("rows",0,1),123),
    ("sets-new",(3,"nativeAllowed"),True),
    ("sets-new",(7,"lost",0,"count"),2),
    ("placements",(0,"result","iterations"),1),
    ("empty-sets",(0,"result","emptySlots"),[]),
    ("smoke-before",("origin",),"wrong"),
    ("smoke-after",("foreverWorker",),"wrong"),
    ("smoke-final",("unverifiedRaidRequest",),200),
    ("before/warrior-worn",("native",),{}),
    ("after/warrior-set",("bestDps","gain"),100),
    ("after/paladin-worn",("native","gain"),500),
    ("after/paladin-empty",("bestDps","changes",0,"item","id"),9476),
    ("preview/replay",(0,"gain"),3.2),
    ("after/replay",(0,"native","iterations"),100),
    (UI,(0,"foreignGuestHTTP"),200),
    (UI,(1,"rows",0,"clipped"),True),
    (UI,(2,"rows",0,"errors"),["error"]),
    (UI,(3,"native","gain"),123),
    (UI,(1,"rows",1,"profileCaveat"),""),
)


def verify(root):
    audit(root)
    with TemporaryDirectory() as work:
        folder = Path(work)
        for group in ("ui","before","after","preview"):
            shutil.copytree(root/group,folder/group)
        for name in ("effects","a","b","sets-new","native-regen","placements","empty-sets",
                     "smoke-before","smoke-after","smoke-final"):
            shutil.copyfile(root/(name+".json"),folder/(name+".json"))
        for name in ("previous-forever-coverage.csv","previous-remaining.csv","remaining.csv",
                     "forever-coverage.csv"):
            shutil.copyfile(root/name,folder/name)
        audit(folder)
        rejected = []
        for name,keys,value in CASES:
            path = folder/(name+".json")
            original = path.read_bytes()
            doc = read(folder,name)
            current = doc
            for key in keys[:-1]:
                current = current[key]
            require(current[keys[-1]]!=value,"No change")
            current[keys[-1]] = value
            path.write_text(json.dumps(doc))
            try:
                audit(folder)
            except ValueError as exc:
                rejected.append(dict(file=name,path=keys,reason=str(exc)))
            else:
                raise ValueError(f"Accepted change in {name} {keys}")
            finally:
                path.write_bytes(original)
        audit(folder)
        return rejected


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    print(json.dumps(verify(parser.parse_args().folder),indent=2))
