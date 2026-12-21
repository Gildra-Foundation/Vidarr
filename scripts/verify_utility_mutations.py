"""Confirm the offline audit rejects changes to captured reports in a temporary directory."""
import argparse
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from gear_utility_audit import audit,read,require

UI = "ui/forever-utility-dev"
CASES = (
    ("effects",("items",0,"group"),"verified"),
    ("a",("rows",0,"stripped"),"changed"),
    ("b",("rows",0,"probe"),"changed"),
    ("native-utility",("rows",0,1),123),
    ("scope",("mutations",),0),
    ("scope",("denied",),0),
    ("placements-a",(0,"result","iterations"),1),
    ("placements-b",(0,"result","unmodeledUtilitySpell"),0),
    ("smoke-before",("origin",),"wrong"),
    ("smoke-after",("foreverWorker",),"wrong"),
    ("smoke-final",("unverifiedRaidRequest",),200),
    ("before/shoulder",("native",),{}),
    ("after/head",("bestDps","gain"),100),
    ("after/duration",("bestDps","gain"),300),
    ("after/plate",("native","gain"),500),
    ("after/neck",("bestDps","changes",0,"item","id"),3748),
    ("preview/replay",(0,"gain"),3.2),
    ("after/replay",(0,"native","iterations"),100),
    (UI,(0,"foreignGuestHTTP"),200),
    (UI,(1,"rows",0,"clipped"),True),
    (UI,(2,"rows",0,"errors"),["error"]),
    (UI,(3,"native","gain"),123),
    (UI,(1,"rows",1,"profileCaveat"),""),
    (UI,(0,"rows",1,"utilityNote"),""),
)


def verify(root, additional=False):
    if additional:
        from gear_utility_extra import audit as check
        renamed = {"before/shoulder":"before/seal", "after/head":"after/gloves",
                   "after/plate":"after/treads", "after/neck":"after/spirit",
                   UI:"ui/forever-utility-extra-dev"}
        cases = [(renamed.get(n,n),path,value) for n,path,value in CASES] + [
            ("dungeon-review",(0,"published"),0),
            ("item-review",("rows",0,"samples","recorder",0),1),
            ("previous-native-utility",("rows",0,1),123),
            ("after/treads-fury",("bestDps","changes",0,"sources",0,"npcId"),3887),
            ("after/seal-ret",("native","changes","finger1"),6693),
            ("after/spirit",("native","unmodeledUtilitySpell"),1292121),
            (renamed[UI],(4,"rows",3,"overflow"),1),
        ]
    else:
        check, cases = audit, CASES
    check(root)
    with TemporaryDirectory() as work:
        folder = Path(work)
        for group in ("ui","before","after","preview"):
            shutil.copytree(root/group,folder/group)
        for name in ("effects","a","b","scope","native-utility","placements-a","placements-b",
                     "smoke-before","smoke-after","smoke-final"):
            shutil.copyfile(root/(name+".json"),folder/(name+".json"))
        if additional:
            for name in ("previous-native-utility.json","dungeon-review.json","item-review.json"):
                shutil.copyfile(root/name,folder/name)
        for name in ("previous-forever-coverage.csv","previous-remaining.csv","remaining.csv",
                     "forever-coverage.csv"):
            shutil.copyfile(root/name,folder/name)
        check(folder)
        rejected = []
        for name,keys,value in cases:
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
                check(folder)
            except ValueError as exc:
                rejected.append(dict(file=name,path=keys,reason=str(exc)))
            else:
                raise ValueError(f"Accepted change in {name} {keys}")
            finally:
                path.write_bytes(original)
        check(folder)
        return rejected


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--additional",action="store_true")
    args = parser.parse_args()
    print(json.dumps(verify(args.folder,args.additional),indent=2))
