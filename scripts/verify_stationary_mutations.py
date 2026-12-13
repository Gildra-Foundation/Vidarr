"""Reject tampering with the raw observations, route, measurements and UI."""
from pathlib import Path
import argparse
import json
import shutil
import tempfile

from gear_stationary_audit import audit


def verify(root):
    audit(root)
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)/"audit"
        shutil.copytree(root, folder, ignore=shutil.ignore_patterns("*.zip"))
        for name, keys, value in (
            ("complete", ("cases","smelting","winner"),22313),
            ("primary-stats", ("spirit","scores"),"bad"),
            ("a", ("rows",0,"samples"),1),
            ("b", ("rows",0,"nativeSamples"),1),
            ("baseline", ("movement","blank"),"bad"),
            ("table", ("rows",0,3),"bad"),
            ("preview", ("smelting","native","iterations"),2),
            ("ui/forever-stationary-dev", (0,"rows",0,"utilityNote"),""),
            ("before/smelting", ("revision",),"bad"),
            ("preview", ("revival","gain"),0),
            ("replay", ("smelting","native","gain"),True),
            ("after/smelting", ("bestDps","changes",0,"item","id"),0),
            ("after/smelting", ("native","gain"),False),
            ("after/revival", ("bestDps","changes",0,"sources",0,"npcId"),0),
            ("after/smelting", ("scored",),1),
            ("after/revival", ("slots",0),15),
            ("smoke-final", ("web",),"unhealthy"),
            ("ui/forever-stationary-dev", (0,"foreignGuestHTTP"),200),
            ("ui/forever-stationary-dev", (0,"rows",1,"overflow"),1),
            ("ui/forever-stationary-dev", (0,"rows",0,"primaryError"),"wrong"),
            ("ui/forever-stationary-dev", (1,"rows",2,"clipped"),True),
            ("ui/forever-stationary-dev", (1,"rows",1,"profileCaveat"),""),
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
