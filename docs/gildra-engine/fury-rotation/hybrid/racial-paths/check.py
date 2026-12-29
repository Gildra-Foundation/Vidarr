"""Reconcile the archived run and check isolated matched-strength contrasts."""

import csv
from math import isclose, isfinite
from pathlib import Path
from statistics import median


def rows(name, sep="\t"):
    with Path(__file__).with_name("scores.tsv").parent.joinpath(name).open() as source:
        return list(csv.DictReader(source, delimiter=sep))


def key(row):
    return tuple(row[k] for k in ("control", "branch", "seed", "groups"))


raw = rows("scores.tsv")
assert len(raw) == 20
seen = {key(v): v for v in raw if v["actual"] == "1"}
controls = [v for v in rows("../profile-plate/scores.tsv") if v["id"] == "0"]
assert len(controls) == 6 and len(seen) == 12
for c in controls:
    assert all(c[k] == seen[key(c)][k] for k in ("dps", "se"))
print("exact DPS and SE matches in previous run:", len(controls))
sources = "lightning clap blast slayer bladestorm bloodbath wounds rend gushing odyn".split()
pairs = [v for v in raw if v["actual"] == "0"]
assert len({key(v) for v in pairs}) == len(pairs) == 8
print("control branch original replacement original_dps new_dps change_pct se_pp")
for pair in pairs:
    base = seen[key(pair)]
    assert {pair["race"], base["race"]} == {"dwarf", "pandaren"}
    for k in ("strength", "crit", "decisions", "rampage", "execute"):
        assert pair[k] == base[k]
    sign = 1 if pair["race"] == "dwarf" else -1
    for k in sources + ["dps"]:
        a, b = float(base[k]), float(pair[k])
        assert isfinite(a) and isfinite(b) and a >= 0 and b >= 0
        assert a == b == 0 or sign * (b - a) > 0, (key(pair), k, a, b)
    dps_a, dps_b = float(base["dps"]), float(pair["dps"])
    gain, error = float(pair["racial_gain_pct"]), float(pair["se_pp"])
    assert isclose(gain, (dps_b / dps_a - 1) * 100, abs_tol=1e-10)
    assert 0 < error < abs(gain)
    if pair["groups"] == "512":
        print(pair["control"], pair["branch"], base["race"], pair["race"],
              f"{dps_a:.2f} {dps_b:.2f} {gain:+.6f} {error:.6f}")
mutations = rows("mutations.csv", ",")
assert len(mutations) == 17
assert [m["status"] for m in mutations] == ["clean"] + ["killed"] * 15 + ["clean"]
assert all(m["failed"] and m["exit"] == "101" for m in mutations[1:-1])
print("compiled mutations killed:", len(mutations) - 2)
for workers in ("1", "2"):
    data = [v for v in rows("time.csv", ",") if v["workers"] == workers]
    assert len(data) == 3
    wall = [float(v["wall_s"]) for v in data]
    cpu = [float(v["user_s"]) + float(v["sys_s"]) for v in data]
    rss = max(int(v["max_rss_kib"]) for v in data) / 1024
    print(f"{workers} workers: median {median(wall):.3f}s "
          f"[{min(wall):.3f}, {max(wall):.3f}], CPU {median(cpu):.3f}s, max RSS {rss:.2f} MiB")
