"""Reconcile each archived market row with the full and timed Rust outputs."""

import csv
from pathlib import Path
import re
import sys
from mutate import edits

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
REFERENCE = BASE / "ancestral-market"


def require(ok, label):
    if not ok:
        raise ValueError(label)


def rows(path):
    with path.open() as stream:
        return list(csv.DictReader(stream))


def extract(raw, tag):
    return re.findall(rf"\b{tag},([^\n]+)", raw)


def audit(data, width, logs):
    raw = (logs / "lib.log").read_text()
    timed = (logs / "pass.log").read_text()
    tests = [raw]
    if width > 40:
        tests.append((logs / "cli.log").read_text())
    summary = []
    for source in tests:
        outcome = re.findall(
            r"^test result: ok\. (\d+) passed; 0 failed; (\d+) ignored;", source, re.M
        )
        names = re.findall(r"^test ([\w:]+) \.\.\. ", source, re.M)
        require(
            len(outcome) == 1
            and sum(map(int, outcome[0])) == len(set(names)) == len(names),
            "test inventory",
        )
        summary.extend([f"passed {outcome[0][0]} ignored {outcome[0][1]}", *names])
    (data / "tests.txt").write_text("\n".join(summary) + "\n")
    for tag, name in [
        ("decisions", "decisions"),
        ("support", "views"),
        ("faction_mask", "masks"),
    ]:
        expected = (REFERENCE / f"{name}.csv").read_text().splitlines()
        result = extract(raw, tag)
        if name == "masks":
            require(result == expected[1:], "source masks changed")
            continue
        require(result == extract(timed, tag), f"nonidentical repeated {name}")
        require(len(result) == width * 14, name)
        # Keep the original three-control ordering and all old decisions.
        keep = set(expected[1:])
        require([line for line in result if line in keep] == expected[1:], name)
        # Store only additional entries, including any previous expansion.
        extra = [line for line in result if line not in keep]
        (data / f"{name}.csv").write_text("\n".join([expected[0], *extra]) + "\n")


def validate(data, width):
    old = rows(REFERENCE / "views.csv")
    markets = {(r["snapshot"], r["realm"]): int(r["rows"]) for r in old}
    require(
        len(markets) == 14 and sum(markets.values()) == 428022, "snapshot inventory"
    )
    races = rows(BASE / "racial-gaps/races.csv")
    masks = rows(REFERENCE / "masks.csv")
    require(len(masks) == 143, "restricted items")
    require(len(old) == 560, "base inventory")
    print(
        width,
        "views per market,",
        width * len(markets),
        "views,",
        width * sum(markets.values()),
        "decisions",
    )
    for name in ("views", "decisions"):

        def key(r):
            return r["snapshot"], r["realm"], r["wearer"]

        all_old = {key(r): r for r in rows(REFERENCE / f"{name}.csv")}
        extra = rows(data / f"{name}.csv")
        require(
            len({key(r) for r in extra}) == len(extra) == 14 * (width - 40),
            "added entries",
        )
        require(not all_old.keys() & {key(r) for r in extra}, "duplicate identity")
        if width > 42:
            previous = {46: HERE.parent, 50: BASE / "haranir-market"}[width]
            controls = rows(previous / f"{name}.csv")
            require(
                len(controls) == 14 * (width - 44)
                and all(r in extra for r in controls),
                "previous expansion changed",
            )
        for r in extra:
            snap, realm, who = key(r)
            identity = who[:-2].lower()
            (info,) = [v for v in races if v["race"].replace("_", "") == identity]
            level = who[-2:]
            require(level in ("81", "90"), "level")
            peer = ("Orc" if info["faction"] == "horde" else "Human") + level
            require(r == dict(all_old[snap, realm, peer], wearer=who), who)
            require(int(r["rows"]) == markets[snap, realm], "row count")
        if name == "views":
            added = sorted({r["wearer"] for r in extra})
            require(len(added) == width - 40, "identities")
            for who in added:
                current = [r for r in extra if r["wearer"] == who]
                require(
                    len(current) == 14
                    and sum(int(r["rows"]) for r in current) == 428022,
                    who,
                )
                (info,) = [
                    v for v in races if v["race"].replace("_", "") == who[:-2].lower()
                ]
                bit = 1 << (int(info["m70"]) - 1)
                side = "1" if info["faction"] == "horde" else "2"
                require(
                    all(
                        bool(int(r["low"]) & bit) == (r["side"] == side) for r in masks
                    ),
                    who,
                )
                print(
                    who,
                    "masks",
                    sum(
                        r["side"] == side and r["wrong_slot"] == "false" for r in masks
                    ),
                    "max lots",
                    max(int(r["head"]) + int(r["chest"]) for r in current),
                    "max pairs",
                    max(int(r["pairs"]) for r in current),
                )
    baseline, *changes, restored = rows(data / "mutations.csv")
    for c, label in [(baseline, "baseline"), (restored, "restored")]:
        require(
            c["case"] == label
            and c["status"] == "clean"
            and c["tests"] == "5"
            and c["exit"] == "0"
            and not c["failed"],
            label,
        )
    for row, edit in zip(changes, edits(width), strict=True):
        require(
            tuple(row[k] for k in ("case", "source", "before", "after")) == edit, row
        )
        require(
            row["status"] == "killed"
            and row["failed"]
            and row["tests"] == "5"
            and row["exit"] == "101",
            row,
        )
    print(len(changes), "compiled mutants detected")
    (clock,) = rows(data / "time.csv")
    require(all(float(n) > 0 for n in clock.values()), "timing")
    print(
        "wall s",
        clock["wall_s"],
        "CPU s",
        round(float(clock["user_s"]) + float(clock["sys_s"]), 6),
        "RSS MiB",
        round(int(clock["rss_kib"]) / 1024, 3),
    )


if __name__ == "__main__":
    width, data = int(sys.argv[1]), Path(sys.argv[2])
    if len(sys.argv) > 3:
        audit(data, width, Path(sys.argv[3]))
    validate(data, width)
