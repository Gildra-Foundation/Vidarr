"""Variable haste searches with a shared final policy for both screens."""

from itertools import product
import json
from pathlib import Path
import argparse
from paired_iterations import ByHaste
from retail_search import paired
from retail_search.audit import audit
from retail_search.quality import retention
from time import perf_counter
import marks_search as m
from retail_search.search import screen

BASES = {
    "lock": (550, 610, 1000, 240),
    "tensile": (670, 510, 960, 260),
    "calling": (460, 750, 970, 220),
    "passives": (575, 620, 945, 260),
    "focused": (630, 560, 980, 230),
    "surging": (530, 710, 920, 240),
    "volley": (590, 690, 860, 260),
    "omnium": (580, 840, 760, 220),
    "radiant_edge": (655, 895, 670, 180),
    "lunar_storm": (495, 1030, 575, 300),
    "moons_blessing": (625, 845, 655, 275),
    "stargazer": (450, 950, 720, 280),
    "hero_seven": (685, 765, 725, 225),
    "mid2_class": (735, 665, 815, 185),
    "both_procs": (565, 710, 880, 245),
    "pierce": (575, 770, 835, 220),
    "salvo": (640, 580, 930, 250),
    "kill": (540, 730, 900, 230),
    "quick": (620, 620, 890, 270),
    "unstable": (560, 670, 930, 240),
    "aim3": (630, 630, 910, 230),
    "aim_mid": (600, 730, 810, 260),
    "quiver": (610, 590, 940, 260),
    "quiver_fire": (540, 770, 850, 240),
    "fire": (520, 640, 970, 270),
    "fire_aim": (590, 720, 840, 250),
    "resets": (570, 680, 900, 250),
}
BLOCK = 250
LOOKS = (2000, 5000, 10000, 20000, 40000)


def grid(build):
    c, h, mastery, v = BASES[build]
    return [
        [level, c + x, h + y, mastery - x - y - z, v + z]
        for level, x, y, z in product(
            (295, 292, 281), (0, -64, 64, 128), (0, -96, 96, 192), (0, 48)
        )
    ]


def seed(build, method):
    return {
        "lock": 117000000,
        "tensile": 118000000,
        "calling": 119000000,
        "passives": 135000000,
        "focused": 137000000,
        "surging": 138000000,
        "resets": 139000000,
        "volley": 241000000,
        "omnium": 310000000,
        "radiant_edge": 306000000,
        "lunar_storm": 298000000,
        "moons_blessing": 294000000,
        "stargazer": 290000000,
        "hero_seven": 285000000,
        "mid2_class": 281000000,
        "both_procs": 271000000,
        "pierce": 251000000,
        "salvo": 242000000,
        "kill": 231000000,
        "quick": 232000000,
        "unstable": 211000000,
        "aim3": 181000000,
        "aim_mid": 182000000,
        "quiver": 171000000,
        "quiver_fire": 172000000,
        "fire": 151000000,
        "fire_aim": 152000000,
    }[build] + ("reference", "model").index(method) * 100000


def predict(build, keys):
    rows = grid(build)
    return m.predict_rows([rows[k] for k in keys], build, seed(build, "model") - 1)


def path(build, method, stage):
    return Path(f"mixed_{build}_{method}_{stage}.json")


def rank(sim, build, method):
    rows = grid(build)
    bows = json.loads(m.CACHE.read_text())
    t = perf_counter()
    actual, scores, shortlist = screen(
        range(len(rows)),
        None if method == "reference" else lambda keys: predict(build, keys),
        m.sampler(sim, build, rows, bows),
        seed=seed(build, method),
        reference_n=m.N,
        workers=4,
    )
    result = dict(
        method=actual,
        grid=rows,
        bows=bows,
        talents=m.BUILDS[build],
        scores=scores,
        shortlist=shortlist,
        screen_seconds=perf_counter() - t,
    )
    if actual != method:
        raise ValueError("Unexpected fallback")
    path(build, method, "screen").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )
    print(
        build,
        method,
        result["screen_seconds"],
        shortlist,
        [rows[k][2] for k in shortlist],
        flush=True,
    )


def load_screen(build, method):
    r = json.loads(path(build, method, "screen").read_text())
    rows = grid(build)
    scores = {int(k): x for k, x in r["scores"].items()}
    if (
        r["method"] != method
        or r["grid"] != rows
        or r["bows"] != json.loads(m.CACHE.read_text())
        or r["talents"] != m.BUILDS[build]
        or list(scores) != list(range(len(rows)))
        or not 0 < r["screen_seconds"] < float("inf")
        or sorted(scores, key=lambda k: -scores[k]["dps"])[:5] != r["shortlist"]
    ):
        raise ValueError("Invalid screen")
    if method == "reference":
        if any(
            (v["seed"], v["n"]) != (seed(build, method) + k, m.N)
            for k, v in scores.items()
        ):
            raise ValueError("Unexpected SimC sample")
    elif list(scores.values()) != predict(build, scores):
        raise ValueError("Rust scores changed")
    r["scores"] = scores
    return r


def finish(build, method, sim=None):
    r = load_screen(build, method)
    return check_final(
        r,
        build,
        seed(build, method) + len(r["grid"]),
        path(build, method, "final"),
        sim,
    )


def check_final(r, build, first, file, sim=None, adapter_type=ByHaste):
    adapter = adapter_type(
        sim, build, r["grid"], r["bows"], r["shortlist"], LOOKS[-1] // BLOCK
    )
    if sim:
        final = paired.verify(r["shortlist"], adapter, LOOKS, first, BLOCK)
        file.write_text(
            json.dumps(
                dict(final=final, processes=adapter.jobs), indent=2, allow_nan=False
            )
            + "\n"
        )
    data = json.loads(file.read_text())
    f = data["final"]
    if f["shortlist"] != r["shortlist"]:
        raise ValueError("Wrong finalists")
    audit(f, LOOKS, first, paired_block=BLOCK)
    expected = []
    active = r["shortlist"]
    prev = 0
    for stage in f["rounds"]:
        stop = stage["limit"] // BLOCK
        expected.extend(adapter.plan(active, BLOCK, first + prev, stop - prev))
        prev = stop
        active = stage["remaining"]
    extra = 0
    for actual, job in zip(data["processes"], expected, strict=True):
        if "retry" in actual:
            if len(job["keys"]) < 2:
                raise ValueError("Unexpected retry")
            job["retry"] = adapter.backup(job)
            extra += len(job["keys"]) * job["blocks"] * BLOCK
        if actual != job:
            raise ValueError("Incorrect job")
    return dict(
        **r, final=f, total_seconds=r["screen_seconds"] + f["seconds"], discarded=extra
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("sim", nargs="?")
    parser.add_argument("--stage", choices=["screen", "final", "both"], default="both")
    parser.add_argument("--build", choices=BASES)
    args = parser.parse_args()
    searches = []
    for build in ([args.build] if args.build else BASES):
        results = []
        for method in ("reference", "model"):
            if args.sim and args.stage != "final":
                rank(args.sim, build, method)
            if args.stage != "screen":
                r = finish(build, method, args.sim)
                results.append(r)
                f = r["final"]
                print(
                    build,
                    method,
                    r["screen_seconds"],
                    r["total_seconds"],
                    f["shortlist"],
                    f["remaining"],
                    f["fights"],
                    r["discarded"],
                    flush=True,
                )
        if results:
            quality = m.measure(results[1], results[0], 0)
            searches.append((build, quality))
            print(quality, flush=True)
    if searches:
        # Synthetic grids share the same underlying character.
        print(retention(searches))


if __name__ == "__main__":
    main()
