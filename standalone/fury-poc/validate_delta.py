"""Frozen V1 and current model, same test inputs, independent MC streams per set."""

from pathlib import Path
import math, sys, subprocess, csv, json, statistics, concurrent.futures as cf


def read(name):
    return json.loads(Path(name + ".json").read_text())


def predict(binary, n, seed, v):
    lines = subprocess.check_output(
        [binary, str(n), str(seed), *map(str, v)], text=True
    ).splitlines()
    bb = lines[1].split()
    d = lines[-1].split()
    return [float(d[1]), float(d[3]) / 1.96, float(bb[1]), float(bb[2])]


def collect(old, new, refs, more):
    stats = {k: v for k, v in read("inputs/stats").items() if not k.startswith("MID")}
    stats.update(read("inputs/holdout"))

    def one(pair):
        i, (name, values) = pair
        folder = refs if i < 24 else more
        p = json.loads((Path(folder) / (name + ".json")).read_text())["sim"]["players"][
            0
        ]
        d = p["collected_data"]["dps"]
        assert d["count"] == (2500 if i < 24 else 4000)
        bb = next(a for a in p["stats"] if a["name"] == "bloodbath")
        ref = [
            d["mean"],
            d["mean_std_dev"],
            bb["num_executes"]["mean"],
            bb["actual_amount"]["mean"] / 300,
        ]
        seed = 960012 + i
        return name, dict(
            holdout=i >= 24,
            simc=ref,
            old=predict(old, 20000, seed, values),
            new=predict(new, 20000, seed, values),
        )

    with cf.ThreadPoolExecutor(4) as pool:
        raw = dict(pool.map(one, enumerate(stats.items())))
    for i, (name, entry) in enumerate(read("confirmation").items()):
        raw[name]["confirm"] = [
            entry[:2],
            entry[2:],
            predict(
                new,
                100000,
                863216 + list(read("inputs/stats")).index(name),
                stats[name],
            )[:2],
        ]
    Path("delta_raw.json").write_text(json.dumps(raw, indent=2) + "\n")


if len(sys.argv) > 1:
    collect(*sys.argv[1:])
raw = read("delta_raw")
engines = ["simc", "old", "new"]


def delta(k, b):
    return [raw[k][e][0] - raw[b][e][0] for e in engines]


def margin(k, b):
    return 1.96 * math.hypot(raw[k]["simc"][1], raw[b]["simc"][1])


def metrics(keys):
    pairs = [
        (k, k.split("-")[0] + "-base")
        for k in keys
        if not k.endswith("-base") or raw[k]["holdout"]
    ]
    ds = [delta(k, b) for k, b in pairs]
    strong = [v for v, (k, b) in zip(ds, pairs) if abs(v[0]) > margin(k, b)]
    print(len(ds), "substitutions, significant", len(strong))
    for i, e in enumerate(engines[1:], 1):
        err = [abs(v[i] - v[0]) for v in ds]
        print(
            e,
            "MAE max bias direction MAPE_DPS BBcast_MAE BBdps_MAE",
            *[
                round(x, 4)
                for x in [
                    statistics.mean(err),
                    max(err),
                    statistics.mean(v[i] - v[0] for v in ds),
                    sum(v[0] * v[i] > 0 for v in strong),
                    100
                    * statistics.mean(
                        abs(raw[k][e][0] / raw[k]["simc"][0] - 1) for k in keys
                    ),
                    *[
                        statistics.mean(
                            abs(raw[k][e][j] - raw[k]["simc"][j]) for k in keys
                        )
                        for j in [2, 3]
                    ],
                ]
            ]
        )


for group in [False, True, None]:
    keys = [k for k in raw if group is None or raw[k]["holdout"] == group]
    metrics(keys)
with open("deltas.csv", "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f, lineterminator="\n")
    w.writerow(
        [
            "Профиль",
            "Замена",
            "Новая проверка",
            "DPS SimC",
            "DPS Rust до",
            "DPS Rust после",
            "Прирост SimC",
            "Прирост Rust до",
            "Прирост Rust после",
            "Ошибка прироста до",
            "Ошибка прироста после",
            "±95% прирост SimC",
            "Bloodbath SimC, применений",
            "Bloodbath до",
            "Bloodbath после",
            "DPS Bloodbath SimC",
            "DPS Bloodbath до",
            "DPS Bloodbath после",
        ]
    )
    for k, r in raw.items():
        name, code = k.split("-")
        b = name + "-base"
        d = delta(k, b)
        w.writerow(
            [
                name,
                code,
                "да" if r["holdout"] else "нет",
                *[
                    round(v, 3)
                    for v in [
                        *[r[e][0] for e in engines],
                        *d,
                        d[1] - d[0],
                        d[2] - d[0],
                        margin(k, b) if k != b else 0,
                        *[r[e][j] for j in (2, 3) for e in engines],
                    ]
                ],
            ]
        )
for name in ["Elkardia", "Panda81", "Human90"]:
    print(name)
    for h in (False, True):
        keys = [k for k in raw if k.startswith(name) and (h or not raw[k]["holdout"])]
        print([max(keys, key=lambda k: raw[k][e][0]) for e in engines])
    a, b = [raw[name + "-" + x]["confirm"] for x in ["light_whirl", "whirl"]]
    print(
        "ring",
        [
            (round(x[0] - y[0], 2), round(1.96 * math.hypot(x[1], y[1]), 2))
            for x, y in zip(a, b)
        ],
    )
# Isolate the effect of replacing the ring while keeping the main hand fixed.
with open("rings.csv", "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f, lineterminator="\n")
    w.writerow(
        [
            "Профиль",
            "Кольцо",
            "Оружие",
            "Прирост SimC",
            "Прирост Rust до",
            "Прирост Rust после",
            "±95% SimC",
            "Ошибка до",
            "Ошибка после",
        ]
    )
    isolated = []
    for k, r in raw.items():
        if not r["holdout"]:
            continue
        name, code = k.split("-")
        ring, weapon = code.split("_")
        base = name + "-" + weapon
        ds = delta(k, base)
        isolated.append(ds)
        w.writerow(
            [
                name,
                ring,
                weapon,
                *[
                    round(x, 3)
                    for x in [*ds, margin(k, base), ds[1] - ds[0], ds[2] - ds[0]]
                ],
            ]
        )
    print(
        "Ring-only MAE",
        *[round(statistics.mean(abs(v[i] - v[0]) for v in isolated), 3) for i in [1, 2]]
    )
