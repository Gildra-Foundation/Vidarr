"""Ensure incomplete or altered tank measurements cannot pass the archived replay."""

import json
import shutil
import sys
import tempfile
from pathlib import Path

from gear_tank_mixed import audit

CASES = (
    ("seeds", ("rows", 0, "seed"), 739391),
    ("magic", ("rows", 2, "base", "samples"), 748),
    ("melee", ("rows", 0, "base", "dtps"), 1),
    ("seeds", ("results", 0, "delta"), 0),
    ("expanded", ("rows", 1, "base", "sources", "spell_nuke", "executions"), 16),
    ("expanded", ("rows", 2, "tests", "251135", "sources", "melee_main_hand", "amount"), 0),
    ("expanded", ("rows", 3, "tests", "251153", "deaths"), 1),
    ("first", ("rows", 1, "trials", 0, "dtps"), 1),
    ("dev581", ("executions",), 28),
    ("dev581", ("rows", 0, "tank", 2, "after", "samples"), 749),
    ("dev268", ("rows", 0, "tank", 2, "after", "dtps"), 1),
    ("dev581", ("rows", 4, "eligible"), True),
)


def verify(root):
    audit(root, "dev")
    rejected = []
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)
        for name in ("first", "repeat", "melee", "magic", "seeds", "expanded", "dev268", "dev581",
                     "tank-alternatives", "tank-direct-alternatives"):
            shutil.copyfile(root/(name+".json"), folder/(name+".json"))
        for name, keys, value in CASES:
            path = folder / (name+".json")
            original = path.read_bytes()
            doc = json.loads(original)
            parent = doc
            for key in keys[:-1]:
                parent = parent[key]
            if parent[keys[-1]] == value:
                raise ValueError("Unchanged measurement")
            parent[keys[-1]] = value
            path.write_text(json.dumps(doc))
            try:
                audit(folder, "dev")
            except ValueError as exc:
                rejected.append(dict(file=name, path=keys, reason=str(exc)))
            else:
                raise ValueError(f"Undetected change in {name}, {keys}")
            finally:
                path.write_bytes(original)
        audit(folder, "dev")
    return rejected


if __name__ == "__main__":
    print(json.dumps(verify(Path(sys.argv[1])), indent=2))
