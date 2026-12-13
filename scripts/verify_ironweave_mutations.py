"""Reject tampering with the raw observations, route, measurements and UI."""
from pathlib import Path
import argparse
import json
import shutil
import tempfile

from gear_ironweave_audit import audit


def verify(root):
    audit(root)
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)/"audit"
        shutil.copytree(root, folder, ignore=shutil.ignore_patterns("*.zip"))
        for name, keys, value in (
            ("complete", ("cases","wrist","winner"),22313),
            ("primary", ("rows",0,"full"),"altered"),
            ("slots", (0,"rejectedPair"),False),
            ("slots", (2,"native","iterations"),2),
            ("sets", (2,"missing"),[]),
            ("table", ("rows",0,"starts"),1),
            ("table", ("rows",1,"armor"),0),
            ("before/feet", ("revision",),"bad"),
            ("preview", ("pair","gain"),0),
            ("replay", ("head","missing"),True),
            ("after/lost4", ("bestDps","changes",0,"oldItem","id"),0),
            ("after/lost4", ("setEffects","bestDps","unavailable"),False),
            ("after/wrist", ("bestDps","changes",0,"sources",0,"npcId"),0),
            ("after/magelegs", ("scored",),1),
            ("after/locklegs", ("slots",0),15),
            ("smoke-final", ("web",),"unhealthy"),
            ("ui/forever-ironweave-dev", (0,"foreignGuestHTTP"),200),
            ("ui/forever-ironweave-dev", (0,"rows",1,"overflow"),1),
            ("ui/forever-ironweave-dev", (0,"rows",0,"setLines",0),"wrong"),
            ("ui/forever-ironweave-dev", (1,"rows",2,"clipped"),True),
            ("ui/forever-ironweave-dev", (1,"rows",1,"profileCaveat"),""),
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
