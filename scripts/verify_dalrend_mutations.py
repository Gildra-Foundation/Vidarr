"""Reject tampering with the raw observations, route, measurements and UI."""
from pathlib import Path
import argparse
import json
import shutil
import tempfile

from gear_dalrend_audit import audit


def verify(root):
    audit(root)
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)/"audit"
        shutil.copytree(root, folder, ignore=shutil.ignore_patterns("*.zip"))
        for name, keys, value in (
            ("reference", ("cases","pair","base"), 1),
            ("bonus", ("rows","warrior-fury","dpsPerUnit"), 50),
            ("table", ("rows",0,"after"), "wrong"),
            ("preview", ("main","native","gain"), 0),
            ("replay", ("finish","native","gain"), 0),
            ("before/finish", ("revision",), "other"),
            ("after/finish", ("native","dps"), 0),
            ("after/finish", ("bestDps","changes",0,"sources",0,"npcId"), 1),
            ("after/finish", ("setEffects","bestDps","gain"), 0),
            ("after/main", ("bestDps","gain"), 100),
            ("after/pair", ("scored",), 1),
            ("after/off", ("slots",0), 16),
            ("locked-after/quick-main", ("bestDps","changes"), [{"slot":"OffHand"}]),
            ("locked-after/full-main", ("visited",), 7),
            ("locked-after/full-both", ("bestDps","changes"), []),
            ("locked-before/quick-main", ("bestDps","gain"), 0),
            ("smoke-final", ("web",), "unhealthy"),
            ("ui/forever-dalrend-dev", (0,"foreignGuestHTTP"), 200),
            ("ui/forever-dalrend-dev", (0,"rows",1,"overflow"), True),
            ("ui/forever-dalrend-dev", (0,"rows",0,"bosses",0), "wrong"),
            ("ui/forever-dalrend-dev", (0,"rows",2,"setLines"), []),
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
