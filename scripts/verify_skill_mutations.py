"""Reject tampering with the raw observations, route, measurements and UI."""
from pathlib import Path
import argparse
import json
import shutil
import tempfile

from gear_skill_audit import audit


def verify(root):
    audit(root)
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)/"audit"
        shutil.copytree(root, folder, ignore=shutil.ignore_patterns("*.zip"))
        for name, keys, value in (
            ("reference", ("cases","18505","winner"),18505),
            ("reference", ("cases","280068","rejected",0),0),
            ("table", ("rows",0,1),22207),
            ("full/rogue-combat-280068-off_hand", ("skill","off"),300),
            ("full/hunter-marksmanship-17754-legs", ("starts",),2),
            ("full/warrior-fury-18505-waist", ("restored",),"bad"),
            ("slots", (0,"gain"),0),
            ("occupied", ("job","bestDps","changes",0,"oldItem","id"),280068),
            ("armor", ("rows",0,"baseArmor"),0),
            ("primary", ("rows",0,"full"),"bad"),
            ("preview", ("9414","gain"),0),
            ("replay", ("18505","unsupported"),False),
            ("before/280068", ("revision",),"other"),
            ("after/280068", ("native","dps"),0),
            ("after/18505", ("bestDps","changes",0,"sources",1,"npcId"),14321),
            ("after/280026", ("bestDps","gain"),10),
            ("after/22207", ("scored",),1),
            ("after/17754", ("slots",0),15),
            ("after/9414", ("domainExhausted",),False),
            ("smoke-final", ("web",),"unhealthy"),
            ("ui/forever-skills-dev", (0,"foreignGuestHTTP"),200),
            ("ui/forever-skills-dev", (0,"rows",1,"overflow"),1),
            ("ui/forever-skills-dev", (0,"rows",0,"bosses",0),"wrong"),
            ("ui/forever-skills-dev", (1,"rows",2,"clipped"),True),
            ("ui/forever-skills-dev", (2,"rows",1,"profileCaveat"),""),
            ("ui/forever-skills-dev", (5,"rows",1,"line"),"DPS · Δ"),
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
