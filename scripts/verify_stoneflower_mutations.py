"""Reject tampering with the raw observations, route, measurements and UI."""
from pathlib import Path
import argparse
import json
import shutil
import tempfile

from gear_stoneflower_audit import audit


def verify(root):
    audit(root)
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)/"audit"
        shutil.copytree(root, folder, ignore=shutil.ignore_patterns("*.zip"))
        for name, keys, value in (
            ("complete", ("cases","druid","winner"),22313),
            ("primary", ("rows",0,"scores"),"altered"),
            ("table", ("rows",0,"losses"),1),
            ("preview", ("hunter","native","iterations"),2),
            ("primary", ("rows",2,"bonusDelta"),1),
            ("table", ("rows",0,"starts"),1),
            ("table", ("rows",1,"armor"),0),
            ("before/druid", ("revision",),"bad"),
            ("preview", ("priest","gain"),0),
            ("replay", ("druid","native","gain"),True),
            ("after/druid", ("bestDps","changes",0,"oldItem","id"),0),
            ("after/druid", ("native","unmodeledHealthPer5"),False),
            ("after/priest", ("bestDps","changes",0,"sources",0,"npcId"),0),
            ("after/hunter", ("scored",),1),
            ("after/shaman", ("slots",0),15),
            ("smoke-final", ("web",),"unhealthy"),
            ("ui/forever-stoneflower-dev", (0,"foreignGuestHTTP"),200),
            ("ui/forever-stoneflower-dev", (0,"rows",1,"overflow"),1),
            ("ui/forever-stoneflower-dev", (0,"rows",0,"utilityNote"),"wrong"),
            ("ui/forever-stoneflower-dev", (1,"rows",2,"clipped"),True),
            ("ui/forever-stoneflower-dev", (1,"rows",1,"profileCaveat"),""),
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
