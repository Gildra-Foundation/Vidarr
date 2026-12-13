"""Confirm the offline audit rejects changes to captured reports in a temporary directory."""
import argparse
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from gear_piercing_audit import audit,read,require

UI = "ui/forever-piercing-dev"
CASES = (
    ("casters",("rows",0,"points"),100),
    ("other",("rows",0,"result"),"changed"),
    ("paladin",("rows",0,"minus"),"changed"),
    ("scope",("mutations",),0),
    ("scope",("targets",),0),
    ("native-piercing",("rows",0,1),123),
    ("stable",("stable","mage-fire"),"changed"),
    ("smoke-before",("origin",),"https://example.org"),
    ("smoke-after",("simulation",),"unhealthy"),
    ("smoke-final",("unverifiedRaidRequest",),202),
    ("before/robe",("native","unsupported"),False),
    ("after/robe",("slots",),[0]),
    ("after/below",("bestDps","gain"),111),
    ("after/wrist",("native",),{"unsupported":True}),
    ("preview/replay",(0,"gain"),3.2),
    ("after/replay",(0,"native","iterations"),100),
    (UI,(0,"foreignGuestHTTP"),200),
    (UI,(1,"rows",0,"clipped"),True),
    (UI,(2,"rows",0,"errors"),["error"]),
    (UI,(3,"native","gain"),123),
)


def verify(root):
    audit(root)
    with TemporaryDirectory() as work:
        folder = Path(work)
        for group in ("ui","before","after","preview"):
            shutil.copytree(root/group,folder/group)
        for name in ("casters","other","paladin","scope","native-piercing","stable",
                     "smoke-before","smoke-after","smoke-final"):
            shutil.copyfile(root/(name+".json"),folder/(name+".json"))
        for name in ("previous-forever-coverage.csv","previous-remaining.csv","remaining.csv",
                     "forever-coverage.csv","grid.txt"):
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
