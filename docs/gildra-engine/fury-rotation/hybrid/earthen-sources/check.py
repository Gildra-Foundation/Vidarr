"""Independent arithmetic, boundary tests and mutations of the offline probe only."""

import csv
from decimal import Decimal as D
import inspect
import json
from pathlib import Path
import sys

import extract

CURVE = [(0, 0), (30, 30), (40, 39), (50, 47), (60, 54), (80, 66), (100, 76), (200, 126)]
CURVE = [(D(x), D(y)) for x, y in CURVE]
NAMES = ["ruby", "emerald", "onyx", "sapphire", "amber"]


def require(ok, label):
    if not ok:
        raise ValueError(label)


def reference(kit, mineral):
    # Accumulate marginal slopes. Use integers for both floors.
    s, armor, *ratings, bonus = kit["stats"]
    mid = kit["level"] == 90
    if mineral != "amber":
        ratings[NAMES.index(mineral)] += 110 if mid else 34
    per = [46, 44, 46, 54] if mid else [13.58403151, 12.99342144, 13.58403151, 15.94647177]
    reduced = []
    for value, divisor in zip(ratings, per, strict=True):
        x = min(200, value / divisor)
        for threshold in (80, 60, 50, 40, 30):
            x -= max(0, min(200, value / divisor) - threshold) / 10
        reduced.append(x)
    c, h, m, v = reduced
    a = 1331 * armor + 1210 * bonus
    strength = (10000 * (s + (620 if mid else 192)) + a) * 105 // 1000000
    ap = strength * 103 // 100 if mid else strength
    return [
        *ratings,
        a / 1000,
        strength,
        ap,
        0.07 + c / 100,
        10000 / ((102 if mid else 100) * (100 + h)),
        m + 8,
        (m + 8) * 0.014,
        v / 100,
    ]


def verify(actual, kit, name):
    expected = reference(kit, name)
    for i, (x, y) in enumerate(zip(actual, expected, strict=True)):
        if not abs(float(x) - y) <= 1e-12:
            raise ValueError(f"{name} column {i}")


def run(project, data):
    levels = data["levels"]
    count = 0
    for level, params in levels.items():
        for point, _ in CURVE:
            for delta in (-1, 0, 1):
                for mineral in NAMES:
                    ratings = [
                        max(
                            0,
                            int(point * D(p))
                            + delta
                            - (params["mineral"] if mineral == NAMES[i] else 0),
                        )
                        for i, p in enumerate(params["per_point"])
                    ]
                    for a, b in [(0, 27), (1001, 0), (1001, 27)]:
                        kit = dict(level=int(level), stats=[277, a, *ratings, b])
                        verify(project(kit, params, mineral, CURVE), kit, mineral)
                        count += 1
    return count


def main(folder):
    data = json.loads((folder / "report.json").read_text())
    with (folder / "probes.csv").open() as source:
        rows = list(csv.reader(source))[1:]
    require(
        len(rows) == 45
        and {(r[0], r[2]) for r in rows} == {(k, n) for k in data["kits"] for n in NAMES},
        "coverage",
    )
    for key, level, mineral, *stats in rows:
        kit = data["kits"][key]
        require(int(level) == kit["level"], key)
        verify(stats, kit, mineral)
    print("verified slots", sum(len(k["slots"]) for k in data["kits"].values()))
    print("verified distinct item IDs", len(data["item_lines"]))
    print("static projections", len(rows))
    print("boundary projections", run(extract.projection, data))
    code = inspect.getsource(extract.convert) + "\n" + inspect.getsource(extract.projection)
    for old, new in [
        ('armor * D("1.10") + bonus', '(armor + bonus) * D("1.10")'),
        ('armor * D("1.10") + bonus', "armor + bonus"),
        ("plates * plates", "plates"),
        ('armored * D("0.10")', 'int(armored * D("0.10"))'),
        ("RATINGS.index(stat)", "(RATINGS.index(stat) + 1) % 4"),
        ('level["mineral"]', 'round(D(level["raw"]))'),
        (
            "if stat in RATINGS:",
            'if stat in RATINGS or stat == "stamina":\n        stat = "crit" if stat=="stamina" else stat',
        ),
        ("return curve[-1][1]", "return value"),
        ("return y + (value - x) * (limit - y) / (end - x)", "return value"),
    ]:
        require(code.count(old) == 1, old)
        scope = vars(extract).copy()
        exec(compile(code.replace(old, new), "<mutation>", "exec"), scope)
        try:
            run(scope["projection"], data)
        except ValueError as exc:
            print("detected", old, "->", new.replace("\n", " "), str(exc))
        else:
            raise RuntimeError(f"survived {old} -> {new}")
    print("restored", run(extract.projection, data))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
