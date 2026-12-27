"""Audit M102 and M106 against both measured decisions and independent basket controls."""

import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path

from .fury90_basket_repeat import load, SEED
from .fury90_joint_audit import verify, read
from .fury90_joint_union import consistent, gain
from .fury90_picker import flatten, ratios
from .fury_report import write

NATIVE = "m102-reference"
HYBRID = "m106-hybrid"
STEM = "fury90-mixed-m106"
PAIRS = Path(__file__).resolve().parents[2] / "docs/gildra-engine/fury90-pairs-m89.csv"


def serial(key):
    return (
        sha256(json.dumps(key, separators=(",", ":")).encode()).hexdigest()
        if key
        else "owned"
    )


def coverage(root):
    def rows(path):
        with path.open() as f:
            return list(csv.DictReader(f))

    result = {}
    pairs = set()
    for expected, native, hybrid in zip(
        rows(PAIRS),
        rows(root / NATIVE / "picker/coverage.csv"),
        rows(root / HYBRID / "picker/coverage.csv"),
        strict=True,
    ):
        if (
            any(
                native[k] != expected[k] or hybrid[k] != expected[k]
                for k in list(expected)[:14]
            )
            or native["direct_classes"] != hybrid["direct_classes"]
        ):
            raise ValueError("coverage changed from M89")
        scope = native["snapshot"], int(native["realm"])
        pair = scope, native["left"], native["right"]
        if pair in pairs:
            raise ValueError("duplicate market pair")
        pairs.add(pair)
        row = result.setdefault(scope, dict(snapshot=scope[0], realm=scope[1], pairs=0))
        row["pairs"] += 1
        for k in (
            "total",
            "conflict",
            "stock",
            "over_budget",
            "affordable",
            "direct",
            "native",
            "repeated",
            "direct_classes",
        ):
            row[k] = row.get(k, 0) + int(native[k])
        for branch, record in (("native", native), ("hybrid", hybrid)):
            key = branch + "_frontier"
            row[key] = row.get(key, 0) + int(record["frontier"])
    if len(result) != 12 or any(row["pairs"] != 120 for row in result.values()):
        raise ValueError("incomplete pair checks")
    return list(result.values())


def incoming(root, name, search):
    data = {s: set() for s in search.groups}
    for line in (root / name / "picker/incoming.jsonl").read_bytes().splitlines():
        row = json.loads(line)
        s = row["snapshot"], row["realm"]
        key = tuple(row["commands"])
        if (
            key in data[s]
            or key not in search.additional[s]
            or search.groups[s][key].cost != row["total"]
        ):
            raise ValueError("incoming purchase changed")
        data[s].add(key)
    return data


def decisions(native, hybrid, ia, ib):
    consistent(native.final, hybrid.final)
    if native.groups.keys() != hybrid.groups.keys():
        raise ValueError("different markets")
    for s, a in native.groups.items():
        b = hybrid.groups[s]
        for k in a.keys() & b.keys():
            if a[k].cost != b[k].cost:
                raise ValueError("different receipt price")
        r, h = native.winners[s], hybrid.winners[s]
        rn, hn = native.finalists[s], hybrid.finalists[s]
        x = gain(native.final[r]["dps"], native.final[()]["dps"])
        y = gain(hybrid.final[h]["dps"], hybrid.final[()]["dps"])
        yield dict(
            snapshot=s[0],
            realm=s[1],
            native_pool=len(a),
            hybrid_pool=len(b),
            native_only=len(a.keys() - b.keys()),
            hybrid_only=len(b.keys() - a.keys()),
            native_incoming=len(ia[s]),
            hybrid_incoming=len(ib[s]),
            incoming_shared=len(ia[s] & ib[s]),
            native_incoming_refined=len(ia[s] & native.refined[s].keys()),
            hybrid_incoming_refined=len(ib[s] & hybrid.refined[s].keys()),
            native_incoming5=len(ia[s] & rn.keys()),
            hybrid_incoming5=len(ib[s] & hn.keys()),
            native_incoming_win=int(r in ia[s]),
            hybrid_incoming_win=int(h in ib[s]),
            shared5=len(rn.keys() & hn.keys()),
            native_in_five=int(r in hn or not r),
            same=int(r == h),
            native_gain_pp=round(x, 6),
            hybrid_gain_pp=round(y, 6),
            native_minus_hybrid_pp=round(x - y, 6),
            hybrid_loss_pp=round(max(0, x - y), 6),
            native_copper=a[r].cost if r else 0,
            hybrid_copper=b[h].cost if h else 0,
            native_winner=serial(r),
            hybrid_winner=serial(h),
        )


def long_results(groups, first, repeat, native, hybrid):
    ratios(flatten(groups), repeat)
    if first.keys() != repeat.keys():
        raise ValueError("different long controls")
    means = {k: (first[k]["dps"] + repeat[k]["dps"]) / 2 for k in first}
    rows = []
    for s, pool in groups.items():
        known = pool.keys() | {()}

        def rank(k):
            return (-means[k], pool[k].cost if k else 0, k)

        leader = min(known, key=rank)

        def loss(k):
            return (
                round(100 * (means[leader] - means[k]) / means[()], 6)
                if k in known
                else ""
            )

        for mode, path in (("native", native), ("hybrid", hybrid)):
            picks = path.finalists[s].keys() | {()}
            chosen = path.winners[s]
            observed = picks & known
            complete = observed == picks
            rows.append(
                dict(
                    snapshot=s[0],
                    realm=s[1],
                    mode=mode,
                    controls=len(pool),
                    top5_measured=len(observed) - 1,
                    decision_measured=int(chosen in known),
                    leader_available=int(leader in path.groups[s] or not leader),
                    leader_refined=int(leader in path.refined[s] or not leader),
                    leader_in_five=int(leader in picks),
                    leader_selected=int(chosen == leader),
                    leader_gain_pp=round(gain(means[leader], means[()]), 6),
                    shortlist_loss_pp=loss(min(observed, key=rank)) if complete else "",
                    selected_loss_pp=loss(chosen),
                    leader=serial(leader),
                    selected=serial(chosen),
                )
            )
    return rows, means


def errors(means, first, second):
    rows = []
    for key, value in sorted(means.items()):
        row = dict(
            command=serial(key),
            simc=round(value, 5),
            simc_gain_pp=round(gain(value, means[()]), 6),
        )
        for name, model in (("short", first), ("refined", second)):
            if key not in model:
                row.update(
                    {name + k: "" for k in ("_dps", "_error_pct", "_delta_error_pp")}
                )
                continue
            dps = model[key]["dps"]
            row[name + "_dps"] = round(dps, 5)
            row[name + "_error_pct"] = round(gain(dps, value), 6)
            row[name + "_delta_error_pp"] = round(
                gain(dps, model[()]["dps"]) - gain(value, means[()]), 6
            )
        rows.append(row)
    return rows


def timing(result):
    t = result.times
    fields = (
        "mode",
        "workers",
        "offers",
        "jobs",
        "new_receipts",
        "new_jobs",
        "rust_jobs",
        "native_jobs",
        "refined",
        "finalists",
        "preparation_s",
        "projection_s",
        "added_combat_s",
        "confirm_s",
        "combat_search_s",
        "to_choice_s",
        "receipts_s",
        "incoming_check_s",
        "full_s",
    )
    return {
        k: round(t[k], 5) if isinstance(t[k], float) else t[k] for k in fields
    } | dict(peak_mib=round(t["tree_rss_bytes"] / 2**20, 2))


def run(root, out):
    exe = root / "m103/gear_pairs"
    print("replaying native decisions", flush=True)
    a = verify(root, NATIVE, exe, False, mixed=True)
    print("replaying hybrid decisions", flush=True)
    b = verify(root, HYBRID, exe, True, passive=True, mixed=True, hunt=True)
    ia = incoming(root, NATIVE, a)
    ib = incoming(root, HYBRID, b)
    chosen = list(decisions(a, b, ia, ib))
    groups, _, first = load(root, root / "m96-baskets")
    repeat = read(root / "m100-repeat/native/scores.jsonl", 2000, SEED)
    controls, means = long_results(groups, first, repeat, a, b)
    second = read(root / HYBRID / "picker/second/rust.jsonl", 200, None)
    out.mkdir(exist_ok=True, parents=True)
    for name, rows in [
        ("timing", [timing(a), timing(b)]),
        ("coverage", coverage(root)),
        ("markets", chosen),
        ("long", controls),
        ("errors", errors(means, b.rust, second)),
    ]:
        write(out / (STEM + "-" + name + ".csv"), rows)
    print("verified", len(chosen), "markets", len(means) - 1, "long purchases")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for key in ("root", "out"):
        p.add_argument(key, type=lambda s: Path(s).resolve())
    run(**vars(p.parse_args()))
