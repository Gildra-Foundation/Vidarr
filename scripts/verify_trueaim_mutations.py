"""Reject tampering with the raw observations, route, measurements and UI."""
from pathlib import Path
import argparse
import json
import shutil
import tempfile

from gear_trueaim_audit import audit


def verify(root):
    audit(root)
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)/"audit"
        shutil.copytree(root, folder, ignore=shutil.ignore_patterns("*.zip"))
        for name, keys, value in (
            ("complete", ("cases","hunter","winner"),22313),
            ("primary", ("rows","hunter-marksmanship","full"),"altered"),
            ("table", ("rows",0,"melee"),1),
            ("preview", ("hunter","native","iterations"),2),
            ("primary", ("rows","shaman-elemental","removed","both","dpsPerUnit"),1),
            ("table", ("rows",0,"iterations"),1),
            ("table", ("rows",1,"stats","rangedHit"),0),
            ("before/hunter", ("revision",),"bad"),
            ("preview", ("shaman","gain"),0),
            ("replay", ("hunter","native","gain"),True),
            ("after/hunter", ("bestDps","changes",0,"item","id"),0),
            ("after/hunter", ("native","gain"),False),
            ("after/shaman", ("bestDps","changes",0,"sources",0,"npcId"),0),
            ("after/hunter", ("scored",),1),
            ("after/shaman", ("slots",0),15),
            ("smoke-final", ("web",),"unhealthy"),
            ("ui/forever-trueaim-dev", (0,"foreignGuestHTTP"),200),
            ("ui/forever-trueaim-dev", (0,"rows",1,"overflow"),1),
            ("ui/forever-trueaim-dev", (0,"rows",0,"primaryError"),"wrong"),
            ("ui/forever-trueaim-dev", (1,"rows",2,"clipped"),True),
            ("ui/forever-trueaim-dev", (1,"rows",1,"profileCaveat"),""),
        ):
            path = folder/(name+".json")
            original = path.read_bytes()
            row = doc = json.loads(original)
            for key in keys[:-1]:
                row = row[key]
            if row[keys[-1]] == value:
                raise ValueError("No replacement")
            row[keys[-1]] = value
            path.write_text(json.dumps(doc))
            try:
                audit(folder)
            except ValueError as exc:
                print("REJECT", name, keys, exc)
            else:
                raise ValueError("Missed mutation")
            finally:
                path.write_bytes(original)
        audit(folder)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    verify(parser.parse_args().root)
