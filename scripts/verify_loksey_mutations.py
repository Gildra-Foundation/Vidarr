"""Reject tampering with the raw observations, route, measurements and UI."""
from pathlib import Path
import argparse
import json
import shutil
import tempfile

from gear_loksey_audit import audit


def verify(root):
    audit(root)
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)/"audit"
        shutil.copytree(root, folder, ignore=shutil.ignore_patterns("*.zip"))
        for name, keys, value in (
            ("reference", ("cases","rogue-combat-1","winner"), 274293),
            ("table", ("rows",0,"attempts"), 1),
            ("targets", ("rogue-combat-1","bonusActive"), False),
            ("targets", ("rogue-combat-8","bonusActive"), True),
            ("targets", ("warrior-fury-4","targetType"), 8),
            ("targets", ("warrior-fury-6","gain"), 0),
            ("preview", ("warrior-fury-1","gain"), 0),
            ("replay", ("rogue-combat-3","unsupported"), False),
            ("before/warrior-fury-1", ("revision",), "other"),
            ("after/rogue-combat-1", ("native","dps"), 0),
            ("after/rogue-combat-3", ("bestDps","changes",0,"sources",0,"npcId"), 3974),
            ("after/warrior-fury-1", ("bestDps","gain"), 10),
            ("after/warrior-fury-3", ("scored",), 1),
            ("after/rogue-combat-1", ("slots",0), 15),
            ("smoke-final", ("web",), "unhealthy"),
            ("ui/forever-loksey-dev", (0,"foreignGuestHTTP"), 200),
            ("ui/forever-loksey-dev", (0,"rows",1,"overflow"), 1),
            ("ui/forever-loksey-dev", (0,"rows",0,"bosses",0), "wrong"),
            ("ui/forever-loksey-dev", (0,"rows",2,"bonus"), "wrong"),
            ("ui/forever-loksey-dev", (1,"rows",3,"utilityNote"), ""),
            ("ui/forever-loksey-dev", (2,"rows",1,"profileCaveat"), ""),
            ("ui/forever-loksey-dev", (3,"rows",1,"line"), "DPS · Δ"),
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
