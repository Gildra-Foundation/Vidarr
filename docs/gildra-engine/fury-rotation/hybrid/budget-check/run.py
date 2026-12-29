"""Preselect low-budget checks by catalogue size alone, then freeze all forecasts."""

from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "equipped-market"))
import series

r = series.reference
ALL = tuple(r.JOBS)
CASES = [
    (i, g) for i in (0, 5, 6, 7, 8, 12, 13) for g in (10, 25, 50, 100, 200, 400, 600)
]
SEEDS = {"audit": 8264117, "plate": 18371833, "control": 24350217}
GROUPS = {"audit": 4096, "plate": 4096, "control": 16384}


def job(i, gold):
    return ALL[i].rsplit("/", 1)[0] + "/" + str(gold * 10000)


def choose(scout):
    if len(scout) != len(CASES) * 3:
        raise ValueError("scout shape")
    selected = {}
    for k, (i, gold) in enumerate(CASES):
        group = scout[3 * k : 3 * k + 3]
        for x in group:
            a = x["audit"]
            if f"{a['snapshot']}/{a['realm']}/{a['budget']}" != job(i, gold):
                raise ValueError("wrong market")
        sizes = [x["frozen"]["unique"] for x in group]
        if min(sizes) >= 6 and 7 <= max(sizes) <= 24:
            selected.setdefault(i, k)
    return list(selected.values())


def record(exe, root, step):
    mode = "audit" if step == "scout" else step
    ids = list(range(len(CASES)))
    if mode != "audit":
        data = json.loads(next((root / "scout").glob("audit-*.json")).read_bytes())
        ids = choose(data)
        if len(ids) != 6:
            raise ValueError("market sizes changed")
        if mode == "control":
            raw = json.loads(next((root / "plate").glob("plate-*.json")).read_bytes())
            if len(raw) != 3 * len(ids) or any(
                len(x["frozen"]["predictions"]) != 5 for x in raw
            ):
                raise ValueError("unfrozen selection")
    r.JOBS[:] = [job(*CASES[i]) for i in ids]
    r.GROUPS = GROUPS[mode]
    r.record(
        exe,
        root / step,
        profiles=series.PROFILES,
        seeds=SEEDS,
        series=lambda: [(mode, range(len(ids)), 3)],
        memory_mib=168 if mode == "control" else 160,
    )


if __name__ == "__main__":
    exe, root = (Path(s).resolve() for s in sys.argv[1:3])
    root.mkdir(exist_ok=True)
    for step in sys.argv[3:] or ("scout", "plate", "control"):
        record(exe, root, step)
