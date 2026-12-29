"""Audit the two-look protection using the persisted paired comparisons."""

import csv
from math import isclose, isfinite
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "focus-market"))
from review import check_final, compare, need


def close(batch, ids, key):
    rows = batch["ranking"]
    need(len(rows) == len(ids) and {r["index"] for r in rows} == ids, key)
    leader = rows[0]
    valid = set()
    for r in rows:
        gap = r["vs_leader"]
        d = leader["dps"] - r["dps"]
        s = gap["se_dps"]
        need(
            isfinite(d)
            and d >= 0
            and 0 <= s < float("inf")
            and gap["index"] == leader["index"]
            and isclose(-gap["delta_dps"], d, abs_tol=1e-8),
            key,
        )
        if d <= 3.3 * s:
            valid.add(r["index"])
    need(
        leader["index"] in valid
        and len(valid) > 1
        and batch["contrasts"]["unresolved"] is True,
        key,
    )
    return valid


def both(a, b, n, depth, seed):
    if "final" not in a:
        return compare(a, b, n, depth, seed)
    key = (a["audit"]["realm"], a["actor"]["race"], a["actor"]["level"])
    f = a["frozen"]
    need(
        f["groups"] == n
        and f["seed"] == seed
        and f["final_offset"] == 5 * n
        and f["final_groups"] == depth
        and f["direct_width_se"] == 3.3
        and b["frozen"] == dict(f, focus_final=True),
        key,
    )
    need(all(a[k] == b[k] for k in ("actor", "audit", "checked", "refined")), key)
    first, second = a["checked"], a["refined"]
    need(
        first["groups"] == n
        and first["seed"] == seed
        and first["contrasts"]["next_groups"] == second["groups"] in (2 * n, 4 * n)
        and second["contrasts"]["next_groups"] == depth
        and first["contrasts"]["width_se"] == second["contrasts"]["width_se"] == 3.3,
        key,
    )
    ids = {0, *(r["index"] for r in f["predictions"])}
    pick = f["predictions"][0]["index"]
    prev = second["ranking"][0]["index"]
    before = {0, pick} | close(second, ids, key)
    keep = before | close(first, ids, key)
    excluded = [x["index"] for x in second["ranking"] if x["index"] not in keep]
    need(
        b["focus"]
        == dict(
            retained=sorted(keep),
            excluded=excluded,
            groups=depth,
            leader=prev,
            width_se=3.3,
        ),
        key,
    )
    need(
        b["summary"]["retained_count"] == len(keep)
        and b["final"]["scope"] == "retained_finalists",
        key,
    )
    origin = (seed + 5 * n * (0x9E3779B97F4A7C15 << 32)) % (1 << 64)
    old = check_final(a, ids, origin, depth, key)
    new = check_final(b, keep, origin, depth, key)
    need(new == {k: old[k] for k in keep}, key)
    x, y = a["summary"], b["summary"]
    if x["leader"] == y["leader"]:
        need(
            [r for r in a["final"]["ranking"] if r["index"] in keep]
            == b["final"]["ranking"],
            key,
        )
    return dict(
        realm=key[0],
        race=key[1],
        level=key[2],
        before=len(ids),
        retained=len(keep),
        protected=len(keep - before),
        pick=pick,
        refined=prev,
        full=x["leader"],
        focus=y["leader"],
        change=int(x["leader"] != y["leader"]),
        unresolved_before=int(x["unresolved"]),
        unresolved=int(y["unresolved"]),
        missing=int(x["leader"] not in keep),
        loss_pp=old[x["leader"]]["gain_pct"] - new[y["leader"]]["gain_pct"],
    )


def verify(mode, folder, verbose):
    sys.path.insert(0, str(BASE / ("focus-" + mode)))
    import audit

    if mode == "queue":
        if folder.name.isdecimal():
            from holdout import SEEDS

            seed = int(folder.name)
            need(seed in SEEDS, "undeclared seed")
            audit.SEED = seed
        rows, metrics = audit.audit(
            folder / "full", folder / "focus", both, enforce_rss=False
        )
        audit.report(rows, metrics, verbose)
        if verbose:
            for label, m in zip(("full", "focus"), metrics, strict=True):
                print(label, "RSS excess MiB", round(max(0, m["peak_mib"] - 192), 4))
    elif mode == "replay":
        data = audit.audit(folder, both)
        rows = data[0]
        if verbose:
            audit.summary(*data)
        else:
            writer = csv.DictWriter(sys.stdout, rows[0], lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    else:
        raise ValueError(mode)
    if verbose:
        print("protected", sum(r["protected"] for r in rows))
    need(
        all(
            not r["change"]
            and not r["missing"]
            and r["unresolved_before"] == r["unresolved"]
            for r in rows
        ),
        "check each difference",
    )


if __name__ == "__main__":
    verify(sys.argv[1], Path(sys.argv[2]), len(sys.argv) > 3)
