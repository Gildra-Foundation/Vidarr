"""Reject tampering with the raw observations, route, measurements and UI."""
from pathlib import Path
import argparse
import json
import shutil
import tempfile

from gear_expertise_audit import audit


def verify(root):
    audit(root)
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)/"audit"
        shutil.copytree(root, folder, ignore=shutil.ignore_patterns("*.zip"))
        for name, keys, value in (
            ("rank", ("zones","blackmaw-hold","winner"),280059),
            ("results", ("rows",0,"full"),"altered"),
            ("seeds/13163", ("rows",0,"seed"),0),
            ("seeds/18392", ("samples",),750),
            ("seeds/280059", ("dpsPerUnit",),0),
            ("table", ("rows",0,"attempts"),1),
            ("table", ("rows",1,"rating"),10),
            ("before", ("revision",),"bad"),
            ("preview", ("blackmaw-hold","gain"),0),
            ("replay", ("blackrock-spire","iterations"),2),
            ("before-after", ("bestDps","changes",0,"oldItem","id"),280059),
            ("spire-after", ("bestDps","changes",0,"sources",0,"npcId"),0),
            ("spire-after", ("scored",),1),
            ("before-after", ("slots",0),15),
            ("smoke-final", ("web",),"unhealthy"),
            ("ui/forever-expertise-dev", (0,"foreignGuestHTTP"),200),
            ("ui/forever-expertise-dev", (0,"rows",1,"overflow"),1),
            ("ui/forever-expertise-dev", (0,"rows",0,"bosses",0),"wrong"),
            ("ui/forever-expertise-dev", (1,"rows",2,"clipped"),True),
            ("ui/forever-expertise-dev", (1,"rows",1,"profileCaveat"),""),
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
