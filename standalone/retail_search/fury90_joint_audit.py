"""Reconstruct the physical and combat stages outside the M90 timer."""

import csv
from dataclasses import dataclass
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory

from .fury90_audit import OFFERS, read_scores
from .fury90_benchmark import peak
from .fury90_inputs import BUDGET
from .fury90_joint import augment
from .fury90_outfits import Outfit
from .fury90_picker import FINAL_SEED, SCREEN_SEED, collect, flatten, ratios, shortlist

# M85 and M88 first passes, before any new joint proposal. These hashes are
# used only in the audit. The timed search cannot read the reference results.
ORIGINAL_NATIVE = "dbae18b991a0f920283eac56a20331c75cb1f5fe9cda5a2a4308ee1be8405df4"
ORIGINAL_RUST = "dbc1f652f147e22cf5c1a8cf92b30836b0ccc1fbe6609175e83c9ae579b365c3"
ORIGINAL_FALLBACK = "50726f69ce77bab01d4d88337d53f10d06f6dd104401322f9b422a598874926f"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path, n, seed):
    rows = read_scores(path)
    base = rows[()]["dps"]
    if any(
        v["n"] != n
        or v.get("seed") != seed
        or v["base"] != base
        or not isfinite(v["dps"])
        for v in rows.values()
    ):
        raise ValueError(f"invalid seed, equipped control or sample size in {path}")
    return rows


def checked(
    folder,
    jobs,
    hybrid,
    second=False,
    policy=None,
    refinement=200,
    *,
    hunt=None,
    formula=None,
):
    if not hybrid:
        path = folder / "scores.jsonl" if second else folder / "screen/scores.jsonl"
        native = read(path, refinement if second else 20, SCREEN_SEED)
        ratios(jobs, native)
        return native, {}
    fallback = {k: v for k, v in jobs.items() if any(p.item is None for p in v.picks)}
    if policy is not None:
        from .fury90_combat import control

        _, owned = control()
        raw = len(fallback)
        fallback = {
            k: v for k, v in fallback.items() if policy.resolve(v, owned) is None
        }
        passive_count = raw - len(fallback)
        stats = json.loads((folder / "screen-times.json").read_bytes())
        if hunt:
            fallback = {
                k: v for k, v in fallback.items() if hunt.inputs(v, owned) is None
            }
            if stats["hunt"] != raw - passive_count - len(fallback):
                raise ValueError("unverified Hunt transition")
        if stats["native_jobs"] != len(fallback) or stats["recovered"] != passive_count:
            raise ValueError("unverified fallback transition")
    rust = read(
        folder / "rust.jsonl", 0 if formula else (refinement if second else 10), None
    )
    if formula:
        from .fury90_expected import evaluate
        from .fury90_combat import control, line
        from .fury90_picker import resolved

        actor = folder / "actor.simc"
        raw, owned = control()
        if actor.read_text() != raw:
            raise ValueError("different formula actor")
        inputs = {(): line(owned, {})}
        for k, plan in jobs.items():
            value = resolved(plan, owned, policy).inputs(owned)
            if value is None:
                value = hunt.inputs(plan, owned)
            if value is not None:
                inputs[k] = value
        if [rust[k]["dps"] for k in inputs] != evaluate(
            formula, actor, inputs.values()
        ):
            raise ValueError("direct formula scores changed")
    if rust.keys() != (jobs.keys() - fallback.keys()) | {()}:
        raise ValueError("missing or unsupported Rust job")
    path = folder / "fallback/scores.jsonl"
    if bool(fallback) != path.exists():
        raise ValueError("incorrect fallback branch")
    native = read(path, refinement if second else 20, SCREEN_SEED) if fallback else {}
    if native:
        ratios(fallback, native)
    return native, rust


def relative(native, rust):
    return {
        k: v["dps"] / v["base"] for rows in (native, rust) for k, v in rows.items() if k
    }


def check_final(path, finalists, first, second, final):
    seen = set()
    selected = {}
    for row in map(json.loads, path.read_bytes().splitlines()):
        scope = row["snapshot"], row["realm"]
        market = finalists[scope]
        keys = [(), *market.keys()]
        rank = row["rank"]
        if len(keys) != 6 or not 0 <= rank < 6 or (scope, rank) in seen:
            raise ValueError("incomplete or duplicated finalists")
        seen.add((scope, rank))
        key = keys[rank]
        plan = market[key] if key else Outfit((), ())
        winner = min(
            keys, key=lambda k: (-final[k]["dps"], market[k].cost if k else 0, k)
        )
        if key == winner:
            selected[scope] = key
        expected = {
            **plan.receipt(scope),
            "total": plan.cost,
            "commands": key,
            "selected": key == winner,
            "rank": rank,
            "first": first.get(key, 1),
            "second": second.get(key, 1),
            **final[key],
        }
        if row != json.loads(json.dumps(expected)):
            raise ValueError("decision disagrees with scored and priced finalists")
    if len(seen) != 6 * len(finalists) or selected.keys() != finalists.keys():
        raise ValueError("missing winners or controls")
    return selected


def receipt_coverage(root, groups):
    with (root / "receipts.csv").open() as f:
        rows = list(csv.DictReader(f))
    seen = set()
    for r in rows:
        key = r["snapshot"], int(r["realm"])
        group = groups[key]
        types = [(bool(p.picks), bool(p.enhancements)) for p in group.values()]
        if (
            key in seen
            or int(r["checked"]) != len(group)
            or int(r["gear_only"]) != types.count((True, False))
            or int(r["mixed"]) != types.count((True, True))
            or int(r["enhancement_only"]) != types.count((False, True))
            or int(r["maximum_copper"]) != max(p.cost for p in group.values())
            or int(r["maximum_copper"]) > BUDGET
        ):
            raise ValueError("physical coverage differs from verified receipts")
        seen.add(key)
    if seen != groups.keys():
        raise ValueError("unverified realm")


@dataclass
class Search:
    groups: dict
    extra: dict
    additional: dict
    native: dict
    rust: dict
    refined: dict
    finalists: dict
    final: dict
    winners: dict
    times: dict


def baseline(folder):
    rust = folder / "first/rust.jsonl"
    native = folder / "first/fallback/scores.jsonl"
    if digest(rust) != ORIGINAL_RUST or digest(native) != ORIGINAL_FALLBACK:
        raise ValueError("initial hybrid screen changed")
    return rust, native


AXES = "d4559c341de752ee17294a0fe2aaa7f31ab4c61540a6a98aaa8422562a6fedc6"


def supplements(market, folder, path, groups, jobs, info, formula=None):
    from .fury90_enhanced_search import extend
    from .fury90_mixed import Mixed

    expected = AXES
    if formula:
        from .fury90_basket_rank import response
        from .fury_report import write

        write(path / "axes.csv", list(response(path, formula, 1, expected=True)))
        expected = digest(path / "axes.csv")
    if digest(folder / "axes.csv") != expected:
        raise ValueError("different equipment response")
    with (folder / "axes.csv").open() as f:
        rows = list(csv.DictReader(f))
    weights = tuple(int(r["milli_dps"]) for r in rows)
    manifest = extend(market, path, groups, jobs, weights)
    if manifest != info["baskets"]:
        raise ValueError("different proposed baskets")
    return Mixed(market, path, weights, float(rows[0]["base"]))


def without_incoming(market, groups, rows):
    from .fury90_enhanced_search import check_receipts

    check_receipts(market)
    ordinary = {s: dict(v) for s, v in groups.items()}
    for row in rows:
        ordinary[row["snapshot"], row["realm"]].pop(tuple(row["commands"]))
    return ordinary


def verify(
    root, name, exe, hybrid, *, passive=False, mixed=False, hunt=False, formula=None
):
    market = root / name
    folder = market / "picker"
    times = json.loads((market / "cold.json").read_bytes())
    info = json.loads((folder / "run.json").read_bytes())
    policy = None
    if passive:
        if not hybrid:
            raise ValueError("passive checks require a hybrid stream")
        from .fury90_passive import Passive

        policy = Passive(market)
    mode = "joint-passive" if passive else "joint"
    if mixed:
        mode += "-mixed"
    deck = None
    if hunt:
        from .fury90_hunt import Hunt

        if not passive:
            raise ValueError("Hunt requires passive verification")
        deck = Hunt(market)
        mode += "-hunt"
    if formula:
        if not (hybrid and passive and mixed and hunt and info["mode"] == "formula"):
            raise ValueError("unexpected formula route")
        mode += "-formula"
    if not hybrid:
        mode += "-native"
    if times["mode"] != mode or times["workers"] != info["workers"]:
        raise ValueError("inconsistent benchmark")
    if digest(folder / "offers.jsonl") != OFFERS or info["offers_sha256"] != OFFERS:
        raise ValueError("missing reference pool")
    if hybrid:
        original_paths = baseline(root / "m90-hybrid/picker" if passive else folder)
    elif mixed:
        original = root / "m90-reference/picker/screen/scores.jsonl"
        if digest(original) != ORIGINAL_NATIVE:
            raise ValueError("modified native baseline")
    elif digest(folder / "screen/scores.jsonl") != ORIGINAL_NATIVE:
        raise ValueError("initial native screen changed")
    with TemporaryDirectory() as tmp:
        path = Path(tmp)
        groups, jobs = collect(market, path)
        old_jobs = set(jobs)
        upgrades = (
            supplements(market, folder, path, groups, jobs, info, formula)
            if mixed
            else None
        )
        native, rust = checked(
            folder / "first" if hybrid else folder,
            jobs,
            hybrid,
            policy=policy,
            hunt=deck,
            formula=formula,
        )
        if mixed and not hybrid:
            previous = read_scores(original)
            if previous.keys() != old_jobs | {()} or any(
                native[k] != v for k, v in previous.items()
            ):
                raise ValueError("previous native jobs changed")
        if passive:
            a, b = map(read_scores, original_paths)
            if (
                (not formula and any(rust.get(k) != row for k, row in a.items()))
                or any(
                    b.get(k) != row
                    for k, row in native.items()
                    if not k or k in old_jobs
                )
                or ((rust.keys() & old_jobs) - a.keys()) != (b.keys() - native.keys())
            ):
                raise ValueError("an unaffected screen changed")
        first = relative(native, rust)
        original = {s: set(v) for s, v in groups.items()}
        extra, manifest = augment(market, path, groups, first, exe, mixed=upgrades)
        files = ["offers.jsonl", "coverage.csv", "additional.jsonl"]
        if mixed:
            if info["incoming"] != upgrades.manifest:
                raise ValueError("different incoming proposals")
            files.extend(["baskets.jsonl", "incoming.jsonl"])
        for file in files:
            if digest(path / file) != digest(folder / file):
                raise ValueError(f"joint replay differs in {file}")
    additional = {s: v.keys() - original[s] for s, v in groups.items()}
    new_count = manifest["count"] + (len(upgrades.rows) if mixed else 0)
    if sum(map(len, additional.values())) != new_count:
        raise ValueError("inconsistent joint counts")
    if any(info["extension"][k] != v for k, v in manifest.items()):
        raise ValueError("incorrect joint manifest")
    a, b = checked(
        folder / "joint", extra, hybrid, policy=policy, hunt=deck, formula=formula
    )
    for stream, part in ((native, a), (rust, b)):
        if (stream.keys() & part.keys()) - {()} or (
            stream and part and stream[()] != part[()]
        ):
            raise ValueError("duplicate or inconsistent joint controls")
        stream.update(part)
    first.update(relative(a, b))
    receipt_coverage(
        market, without_incoming(market, groups, upgrades.rows) if mixed else groups
    )
    refined = shortlist(groups, first, 16)
    if mixed:
        from .fury90_enhanced_search import retain

        retain(refined, groups)
    refinement = info.get("refinement", 200)
    if refinement not in (200, 1000) or (not hybrid and refinement != 200):
        raise ValueError("unexpected refinement depth")
    second = relative(
        *checked(
            folder / "second",
            flatten(refined),
            hybrid,
            True,
            policy,
            refinement,
            hunt=deck,
            formula=formula,
        )
    )
    finalists = shortlist(refined, second, 5)
    final = read(folder / "final/scores.jsonl", 750, FINAL_SEED)
    ratios(flatten(finalists), final)
    winners = check_final(folder / "choices.jsonl", finalists, first, second, final)
    counts = dict(
        offers=sum(map(len, groups.values())),
        jobs=len(first),
        refined=len(second),
        finalists=len(final) - 1,
    )
    if any(info[k] != v for k, v in counts.items()):
        raise ValueError("unexpected pipeline counts")
    times.update(
        counts,
        tree_rss_bytes=peak(root, name),
        rust_jobs=len(rust.keys() - {()}),
        native_jobs=len(native.keys() - {()}),
        projection_s=info["extension"]["project_s"],
        added_combat_s=info["extension"]["combat_s"],
        confirm_s=info["confirm"],
        new_jobs=len(extra),
        new_receipts=new_count,
    )
    return Search(
        groups,
        extra,
        additional,
        native,
        rust,
        refined,
        finalists,
        final,
        winners,
        times,
    )
