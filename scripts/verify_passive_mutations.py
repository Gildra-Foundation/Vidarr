"""Reject modifications to the actual archived passive slot trials and UI results."""
import argparse
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from gear_passive_audit import audit, read, require

UI = "ui/forever-passive-ranged-dev"
CASES = (
    ("caster",("rows",0,"attempts"),1),
    ("other",("hunter","attempts"),0),
    ("scope",("mutations",),0),
    ("native-passive-ranged",("rows",0,2),"0"*64),
    ("full",(0,"result","duration"),60),
    ("repeat",(0,"result","gain"),0),
    ("piercing",("rows",0,"amount"),-1),
    ("piercing-pairs",("paired",0,"changed"),0),
    ("smoke-before",("origin",),"https://example.org"),
    ("smoke-final",("unverifiedRaidRequest",),202),
    ("before/warrior",("native","unsupported"),False),
    ("after/warlock",("slots",),[0]),
    ("after/priest",("bestDps","gain"),0),
    ("after/armor",("native",),{"gain":1}),
    ("after/hunter",("bestDps","gain"),1),
    ("preview/replay",(0,"gain"),3.2),
    ("after/replay",(0,"native","iterations"),100),
    (UI,(0,"foreignGuestHTTP"),200),
    (UI,(1,"rows",0,"clipped"),True),
    (UI,(2,"rows",0,"width"),500),
    (UI,(3,"rows",1,"line"),"DPS · Δ"),
    ("web/"+UI,(2,"rows",0,"primaryError"),"± 0"),
    ("web/"+UI,(1,"rows",2,"line"),"333.37 → 334.37 DPS · Δ 1 ± 0"),
    ("web/queue-f0df28ac9",("rows",0,"duplicateStatus"),200),
    ("web/smoke-final",("web",),"unhealthy"),
)


def verify(root):
    audit(root)
    with TemporaryDirectory() as work:
        folder = Path(work)
        for group in ("ui","before","after","preview"):
            shutil.copytree(root/group,folder/group)
        shutil.copytree(root/"web/ui",folder/"web/ui")
        for name in ("queue-f0df28ac9","smoke-after","smoke-final"):
            shutil.copyfile(root/"web"/(name+".json"),folder/"web"/(name+".json"))
        for name in ("caster","other","full","repeat","scope","native-passive-ranged","piercing",
                     "piercing-pairs","smoke-before","smoke-after","smoke-final"):
            shutil.copyfile(root/(name+".json"),folder/(name+".json"))
        for name in ("previous-forever-coverage.csv","previous-remaining.csv","remaining.csv",
                     "forever-coverage.csv","declined.txt"):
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
