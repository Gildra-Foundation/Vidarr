"""Reject modified measurements, cross-release responses and incorrect browser evidence."""
import argparse
import json
from pathlib import Path
import tempfile
import shutil

from gear_justice_audit import audit


CASES = (
    ("summary", ("warrior-fury", "attackPower", "current"), 880),
    ("results/rogue-combat", (0, "hits"), 0),
    ("results/mage-fire", (0, "current"), "changed"),
    ("regen", ("losses", 0, 6), 1),
    ("passive-ranged", ("attempts", 0, 5), 749),
    ("native-justice", ("rows", 0, 5), "unverified"),
    ("trinket/native-justice-swaps", ("rows", 0, 1), "head"),
    ("trinket/precision", (-1, "n"), 750),
    ("trinket/swaps", (0, "old"), 11815),
    ("trinket/reference", ("rogue-combat-13", "trials", "11810", "gain"), 50),
    ("trinket/preview", (0, "rejected"), 0),
    ("smoke-before", ("origin",), "https://invalid.example"),
    ("smoke-after", ("forever-market",), "unhealthy"),
    ("smoke-final", ("guestSaved",), 1),
    ("before/seal", ("revision",), "changed"),
    ("after/seal-ret", ("native", "dps"), 0),
    ("after/gloves", ("bestDps", "gain"), 1),
    ("after/replay", (0, "gain"), 0),
    ("trinket/after/warrior-fury-13", ("bestDps", "changes", 0, "sources", 0, "npcId"), 1),
    ("trinket/after/rogue-combat-13", ("scored",), 5),
    ("trinket/after/paladin-retribution-12", ("native", "gain"), 12),
    ("ui/forever-justice-dev", (0, "foreignGuestHTTP"), 200),
    ("ui/forever-justice-dev", (1, "rows", 0, "overflow"), 1),
    ("ui/forever-utility-extra-dev", (1, "rows", 1, "errors"), ["error"]),
)


def verify(root):
    audit(root)
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work) / "copy"
        shutil.copytree(root, folder, ignore=shutil.ignore_patterns("*.zip"))
        def test(name, change):
            path = folder / name
            raw = path.read_bytes()
            updated = change(raw)
            if updated == raw:
                raise ValueError(f"No mutation for {name}")
            path.write_bytes(updated)
            try:
                audit(folder)
            except ValueError as exc:
                print("REJECT", name, exc)
            else:
                raise ValueError(f"Undetected change in {name}")
            finally:
                path.write_bytes(raw)

        for file, path, value in CASES:
            def patch(raw):
                doc = row = json.loads(raw)
                for key in path[:-1]:
                    row = row[key]
                if row[path[-1]] == value:
                    raise ValueError("Unchanged value")
                row[path[-1]] = value
                return json.dumps(doc).encode()
            test(file+".json", patch)
        test("placements-a.jsonl", lambda raw: raw.split(b"\n", 1)[1])
        test("placements-b.jsonl", lambda raw: raw + raw.splitlines(keepends=True)[0])
        test("ui/forever-justice-fury-swap-ru-390.png", lambda raw: raw[:8])
        test("forever-coverage.csv", lambda raw: raw.replace(b"Hand of Justice", b"Incorrect"))
        test("remaining.csv", lambda raw: raw + raw.splitlines(keepends=True)[-1])
        audit(folder)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    verify(parser.parse_args().root)
