"""Reject plausible changes in copies of the real area-set evidence."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil

from gear_area_audit import audit, read

UI = "ui/forever-area-sets-dev"
CASES = (
    ("bonuses", ("rows", 1, "both"), 2704),
    ("first", ("rows", 0, "areas", 0, "scores"), "0"*64),
    ("repeat", ("rows", 0, "id"), 275006),
    ("first", ("rows", 0, "stats", "armor"), 36),
    ("smoke-after", ("origin",), "https://example.org"),
    ("smoke-after", ("unverifiedRaidRequest",), 202),
    ("before/271214", ("native", "unsupported"), False),
    ("preview/replay", (0, "gain"), 2.7),
    ("after/replay", (1, "effect", "gained", 0, "count"), 3),
    ("after/275006", ("slots",), [1]),
    ("after/271214", ("native", "gain"), 2.6),
    ("after/275006-pair", ("setEffects", "bestDps", "gain"), 1),
    ("after/276741-pair", ("native",), {"gain": 4}),
    ("after/271207", ("bestDps", "changes", 0, "sources", 0, "npcId"), 1),
    (UI, (0, "foreignGuestHTTP"), 200),
    (UI, (0, "rows", 0, "overflow"), 1),
    (UI, (1, "rows", 0, "setLines"), []),
    (UI, (0, "rows", 0, "width"), 1440),
)


def verify(folder):
    audit(folder)
    with TemporaryDirectory() as work:
        root = Path(work)
        for name in ("forever-coverage.csv", "remaining.csv"):
            shutil.copyfile(folder/name, root/name)
        for group in ("after", "before", "preview", "ui"):
            shutil.copytree(folder/group, root/group)
        for name in ("first", "repeat", "smoke-before", "smoke-after", "bonuses"):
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
