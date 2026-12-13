"""Reject plausible changes in copies of the real health regeneration evidence."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil

from gear_regen_audit import audit, read

CASES = (
    ("a", ("rows", 0, "starts"), 749),
    ("b", ("rows", -1, "losses"), 0),
    ("native-regen", ("rows", 0, 3), "0"*64),
    ("placements", (0, "result", "gain"), 0),
    ("placements", (0, "result", "seed"), 1),
    ("empty-sets", (0, "result", "emptySlots"), []),
    ("empty-sets", (0, "result", "unmodeledHealthPer5"), -1),
    ("smoke-after", ("origin",), "https://example.org"),
    ("smoke-final", ("unverifiedRaidRequest",), 202),
    ("preview/replay", (0, "gain"), 2.7),
    ("after/replay", (1, "native", "iterations"), 20),
    ("before/new", ("slots",), [1]),
    ("after/both", ("native", "gain"), 2.6),
    ("after/life", ("native",), {"gain": 4}),
    ("after/guard", ("bestDps", "gain"), 1),
    ("after/cloth", ("bestDps", "changes", 0, "sources", 0, "npcId"), 1),
    ("ui/before", ("runs", 0, "guestHTTP"), 200),
    ("ui/after", ("shots", 0, "overflow"), 1),
    ("ui/after", ("shots", 0, "scope"), "both"),
    ("ui/after", ("shots", -1, "saved"), 0),
    ("queue-2d04061b6", ("rows", 0, "reopenedAndRetried"), False),
)


def verify(folder):
    audit(folder)
    with TemporaryDirectory() as work:
        root = Path(work)
        for name in ("forever-coverage.csv", "remaining.csv", "previous-forever-coverage.csv", "previous-remaining.csv"):
            shutil.copyfile(folder/name, root/name)
        for group in ("after", "before", "preview", "ui"):
            shutil.copytree(folder/group, root/group)
        for name in ("a","b","guards","native-regen","placements","empty-sets","smoke-before","smoke-after","smoke-final","queue-2d04061b6"):
            shutil.copyfile(folder/(name+".json"), root/(name+".json"))
        rejected = []
        for name, keys, value in CASES:
            path = root/(name+".json")
            original = path.read_bytes()
            doc = read(root, name)
            ref = doc
            for key in keys[:-1]:
                ref = ref[key]
            if ref[keys[-1]] == value:
                raise ValueError(f"No change in {name} {keys}")
            ref[keys[-1]] = value
            path.write_text(json.dumps(doc))
            try:
                audit(root)
            except ValueError as error:
                rejected.append(dict(file=name, path=keys, reason=str(error)))
            else:
                raise ValueError(f"Accepted change in {name} {keys}")
            finally:
                path.write_bytes(original)
        audit(root)
        print(json.dumps(rejected, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    verify(parser.parse_args().folder)
