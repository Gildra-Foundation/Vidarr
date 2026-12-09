"""Reject tampering with the raw observations, route, measurements and UI."""
from pathlib import Path
import argparse
import json
import shutil
import tempfile

from gear_silksand_audit import audit


def verify(root):
    audit(root)
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)/"audit"
        shutil.copytree(root, folder, ignore=shutil.ignore_patterns("*.zip"))
        for name, keys, value in (
            ("reference", ("mage-fire", "main"), 1),
            ("table", ("rows", 0, 0), "wrong"),
            ("preview", ("mage-fire", "gain"), 0),
            ("replay", ("rogue-combat", "dps"), 0),
            ("before/mage-fire", ("locations", 0), "other"),
            ("after/mage-fire", ("native", "dps"), 0),
            ("after/mage-fire", ("bestDps", "changes", 0, "sources", 0, "npcId"), 1),
            ("after/warlock-destruction", ("bestDps", "gain"), 100),
            ("after/rogue-combat", ("scored",), 1),
            ("after/warrior-fury", ("slots", 0), 16),
            ("smoke-final", ("web",), "unhealthy"),
            ("ui/forever-silksand-dev", (0, "foreignGuestHTTP"), 200),
            ("ui/forever-silksand-dev", (0, "rows", 1, "overflow"), True),
            ("ui/forever-silksand-dev", (0, "rows", 0, "bosses", 0), "wrong"),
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
