"""Reject tampering with the raw observations, route, measurements and UI."""
from pathlib import Path
import argparse
import json
import shutil
import tempfile

from gear_mainhand_audit import audit


def verify(root):
    audit(root)
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)/"audit"
        shutil.copytree(root, folder, ignore=shutil.ignore_patterns("*.zip"))
        for name, keys, value in (
            ("complete", ("cases","ripsaw","winner"),22313),
            ("locked-events", (0,"main"),1),
            ("paired", ("locked",),0),
            ("paired", ("rejected",0),0),
            ("after/paired", ("native","noMeleeAttacks"),False),
            ("table", ("rows",0,3),"bad"),
            ("preview", ("paired","native","iterations"),2),
            ("ui/forever-mainhand-dev", (0,"rows",0,"summary"),""),
            ("before/paired", ("revision",),"bad"),
            ("preview", ("lash","gain"),0),
            ("replay", ("paired","native","gain"),True),
            ("after/paired", ("bestDps","changes",0,"item","id"),0),
            ("after/paired", ("native","gain"),False),
            ("after/lash", ("bestDps","changes",0,"sources",0,"npcId"),0),
            ("after/paired", ("scored",),1),
            ("after/lash", ("slots",0),15),
            ("smoke-final", ("web",),"unhealthy"),
            ("ui/forever-mainhand-dev", (0,"foreignGuestHTTP"),200),
            ("ui/forever-mainhand-dev", (0,"rows",1,"overflow"),1),
            ("ui/forever-mainhand-dev", (0,"rows",0,"primaryError"),"wrong"),
            ("ui/forever-mainhand-dev", (0,"rows",2,"clipped"),True),
            ("ui/forever-mainhand-dev", (0,"rows",1,"profileCaveat"),""),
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
