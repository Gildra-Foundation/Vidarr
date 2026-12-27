"""One-swap Fury replay over the seven captured markets. Never issue live orders."""

import argparse
import json
from pathlib import Path
from .fury_build import Native
import time
from .fury_rank import run as rank
from .fury_combinations import singletons
from .fury_confirm import run as confirm


def decisions(groups, checks):
    index = {tuple(x["cmd"]): x for x in checks}
    expected = {()} | {
        tuple(r["commands"]) for rows in groups.values() for r in rows[:5]
    }
    if (
        set(index) != expected
        or len(index) != len(checks)
        or len({(x["n"], x["seed"]) for x in checks}) != 1
    ):
        raise ValueError("incomplete or inconsistent confirmations")
    base = index[()]["dps"]
    for realm, rows in groups.items():
        finalists = []
        for r in rows[:5]:
            check = index[tuple(r["commands"])]
            slot, key, auction, price, item = r["parts"][0]
            oil_warning = slot in ("MAIN_HAND", "OFF_HAND") and check["levels"][0] < 120
            finalists.append(
                dict(
                    slot=slot,
                    key=key,
                    item=item,
                    auction=auction,
                    price=price,
                    level=check["levels"][0],
                    oil_below_minimum=oil_warning,
                    dps=check["dps"],
                    se=check["se"],
                    gain_pp=100 * (check["dps"] / base - 1),
                )
            )
        finalists.sort(key=lambda x: (-x["dps"], x["price"], x["key"]))
        best = finalists[0]
        if best["dps"] <= base:
            status = "keep_in_sample"
        elif best["oil_below_minimum"]:
            status = "verify_oil_eligibility"
        elif best["level"] > 344:
            status = "verify_above_control_level"
        else:
            status = "verify_candidate"
        yield dict(
            realm=realm,
            base=base,
            status=status,
            scope="single_swap",
            complete_market=False,
            finalists=finalists,
        )


def main(root, out, exe, workers, legacy=False, *, m69=False, m76=False, adaptive=None):
    if adaptive is not None and (type(adaptive) is not int or adaptive < 2):
        raise ValueError("use at least two screening trials")
    if sum((legacy, m69, m76, adaptive is not None)) > 1:
        raise ValueError("select one historical revision")
    version = Native.ARCHIVE if legacy else (Native.DROPS if m69 else Native.ENCHANTS)
    version.verify(version.executable(root))
    start = time.monotonic()
    if version == Native.ENCHANTS and not m76:
        from .fury_guard import refine, run

        actor, model, fallback = run(root, out, exe, workers, adaptive=adaptive)
    else:
        rank(
            exe,
            root,
            out,
            20,
            workers,
            bloodlust=not legacy,
            squish=not legacy,
            native_raid=version == Native.ENCHANTS,
        )
    groups = singletons(out / "rank.jsonl")
    if len(groups) != 7 or any(
        len({r["parts"][0][0] for r in rows}) != 16 for rows in groups.values()
    ):
        raise ValueError("incomplete market coverage")
    if adaptive:
        folder = out / "refine"
        folder.mkdir(exist_ok=False)
        groups = refine(root, exe, folder, workers, actor, groups, model, fallback)
    ready = time.monotonic()
    confirm(
        root,
        out,
        750,
        workers,
        181003,
        version=version,
        commands=[r["commands"] for rows in groups.values() for r in rows[:5]],
    )
    with (out / "confirm.jsonl").open() as f:
        report = list(decisions(groups, list(map(json.loads, f))))
    (out / "decisions.json").write_text(json.dumps(report, indent=2) + "\n")
    print("ranking_s", ready - start, "total_s", time.monotonic() - start)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("root", "out", "exe"):
        p.add_argument(arg, type=lambda s: Path(s).resolve())
    p.add_argument("--workers", type=int, default=6)
    p.add_argument(
        "--legacy",
        action="store_true",
        help="reproduce M66 with the original level tables and timings",
    )
    p.add_argument(
        "--m69", action="store_true", help="reproduce M69 with Bloodlust only"
    )
    p.add_argument(
        "--m76",
        action="store_true",
        help="measure the raw model without incoming effect fallback",
    )
    p.add_argument(
        "--adaptive",
        nargs="?",
        type=int,
        const=10,
        metavar="TRIALS",
        help="Revisit 16 distinct inputs before the native final",
    )
    main(**vars(p.parse_args()))
