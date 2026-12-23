from pathlib import Path
import math, statistics, json, csv, sys
from itertools import combinations
from trials import cases

data = json.loads(Path("predictions.json").read_text())
if len(sys.argv) > 1:
    refs = {}
    for name, profile in cases():
        path = Path(sys.argv[1]) / name
        assert path.with_suffix(".simc").read_text() == profile
        p = json.loads(path.with_suffix(".json").read_text())["sim"]["players"][0]
        d = p["collected_data"]["dps"]
        assert d["count"] == 2500
        refs[name] = [d["mean"], d["mean_std_dev"]]
    Path("references.json").write_text(json.dumps(refs, indent=2) + "\n")
refs = json.loads(Path("references.json").read_text())
assert set(data) == set(refs) == set(dict(cases()))


def summarize(rows, output):
    errors = []
    with open(output, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(
            [
                "Профиль",
                "Комплект",
                "SimC DPS",
                "Rust DPS",
                "Ошибка %",
                "Место SimC",
                "Место Rust",
                "SimC ±95%",
                "Rust ±95%",
                "Прирост SimC",
                "Прирост Rust",
            ]
        )
        for name in dict.fromkeys(k.split("-")[0] for k in rows):
            r = {
                k.split("-")[1]: v for k, v in rows.items() if k.startswith(name + "-")
            }
            order = lambda i: sorted(r, key=lambda k: -r[k][i])
            a, b = order(0), order(2)
            err = [abs(100 * (v[2] / v[0] - 1)) for v in r.values()]
            if not name.startswith("MID"):
                errors.extend(err)

            def gap(i, ranking):
                x, y = [r[k] for k in ranking[:2]]
                return (
                    round(x[i] - y[i], 2),
                    round(1.96 * math.hypot(x[i + 1], y[i + 1]), 2),
                )

            pairs = [
                (x, y)
                for x, y in combinations(a, 2)
                if r[x][0] - r[y][0] > 1.96 * math.hypot(r[x][1], r[y][1])
            ]
            print(
                name,
                "MAE%,max%",
                round(statistics.mean(err), 3),
                round(max(err), 3),
                "leaders",
                a[0],
                gap(0, a),
                b[0],
                gap(2, b),
                "pairs",
                sum(r[x][2] > r[y][2] for x, y in pairs),
                len(pairs),
                "loss",
                round(r[a[0]][0] - r[b[0]][0], 2),
            )
            for k in a:
                x, s, y, t = r[k]
                base = r.get("base")
                w.writerow(
                    [
                        name,
                        k,
                        round(x, 2),
                        round(y, 2),
                        round(100 * (y / x - 1), 4),
                        a.index(k) + 1,
                        b.index(k) + 1,
                        round(1.96 * s, 2),
                        round(1.96 * t, 2),
                        round(x - base[0], 2) if base else "",
                        round(y - base[2], 2) if base else "",
                    ]
                )
    print(
        "Thane MAPE",
        statistics.mean(errors),
        "within 1%",
        sum(e <= 1 for e in errors),
        len(errors),
    )


summarize({k: refs[k] + data[k] for k in refs}, "ranking.csv")
if Path("confirmation.json").exists():
    summarize(json.loads(Path("confirmation.json").read_text()), "finalists.csv")
