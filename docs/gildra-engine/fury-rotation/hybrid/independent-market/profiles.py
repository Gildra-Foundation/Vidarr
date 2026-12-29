"""Generate complete independent starting inputs for both levels and all races."""

import csv
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
RACES = (
    "human dwarf tauren goblin blood_elf worgen pandaren highmountain_tauren".split()
)
SOURCES = [
    Path("../fury-poc/hero.simc"),
    HERE.parent / "profile-paths/thane-spec.simc",
    HERE.parent / "profile-paths/thane-class-hero.simc",
    Path("../fury-poc/inputs/MID1.simc"),
]


def create(folder):
    folder.mkdir()
    kits = json.loads((HERE.parent / "independent-gear/kits.json").read_text())
    with (folder / "cases.csv").open("x") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow("profile race level kit talents sha256".split())
        for level in (81, 90):
            for i, race in enumerate(RACES):
                source = SOURCES[i // 3 if level == 81 else 3]
                (talents,) = [
                    l
                    for l in source.read_text().splitlines()
                    if l.startswith("talents=")
                ]
                key = [f"eu{level}", f"eu{level}b", f"us{level}"][i % 3]
                name = f"Independent-{level}-{race}"
                profile = folder / f"{name}.simc"
                lines = [
                    f'warrior="{name}"',
                    f"level={level}",
                    "spec=fury",
                    f"race={race}",
                    talents,
                ]
                lines.extend(
                    f"{slot}={value}" for slot, value in kits[key]["slots"].items()
                )
                profile.write_text("\n".join(lines) + "\n")
                writer.writerow(
                    [
                        profile.name,
                        race,
                        level,
                        key,
                        source.name,
                        sha256(profile.read_bytes()).hexdigest(),
                    ]
                )


if __name__ == "__main__":
    create(Path(sys.argv[1]))
