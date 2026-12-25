"""Combat controls for affordable multi-piece receipts, including equal-cost alternatives."""

import argparse
from collections import Counter, defaultdict
import csv
from concurrent.futures import ThreadPoolExecutor, as_completed
from hashlib import sha256
import json
from pathlib import Path
from .legacy_effect import cases, simulate
from .market_effects import digest


def read(path):
    result = {}
    for line in path.read_text().splitlines():
        row = json.loads(line)
        key = tuple(row[k] for k in ("name", "realm", "setId", "count", "spell"))
        if key in result:
            raise ValueError("duplicate threshold")
        result[key] = row
    return result


def validate_receipt(row):
    if row.get("metadataOnly") or row.get("donor"):
        raise ValueError("metadata-only receipt cannot enter combat")
    picks = row["purchases"]
    retained = row.get("retainedIds", [])
    if (
        not isinstance(retained, list)
        or any(type(i) is not int or i <= 0 for i in retained)
        or not picks
        or len(picks) + len(retained) != row["count"]
        or len(set(retained).union(x[1] for x in picks)) != row["count"]
        or row["count"] < 2
        or row["spell"] not in row["gained"]
        or any(type(x[i]) is not int or x[i] <= 0 for x in picks for i in (1, 3, 4))
        or not 0 < sum(x[-1] for x in picks) == row["total"] <= 12500000
        or any(len({x[i] for x in picks}) != len(picks) for i in (0, 1, 3))
    ):
        raise ValueError("invalid receipt")
    return picks


def selection(actors, first, second):
    a, b = read(first), read(second)
    if a.keys() != b.keys() or len(a) != 3109:
        raise ValueError("different threshold coverage")
    requests = {}
    for key, row in a.items():
        if row["total"] != b[key]["total"]:
            raise ValueError("minimum cost mismatch")
        if row["total"] is None:
            continue
        region, spec = row["name"].split(".")
        for r in (row, b[key]):
            p = validate_receipt(r)
            for _, item, k, _, _ in p:
                requests[region, spec, k] = dict(
                    spec=spec, snapshot=region, key=k, itemId=item
                )
    by_slot = {
        (c["spec"], c["key"], c["slot"]): c for c in cases(actors, requests.values())
    }
    jobs = {}
    links = {}
    for key, row in a.items():
        if row["total"] is None:
            continue
        spec = row["name"].split(".")[1]
        links[key] = []
        for r in (row, b[key]):
            chosen = []
            for raw, item, k, *_ in sorted(r["purchases"]):
                slot = (
                    raw.lower()
                    .replace("trinket_", "trinket")
                    .replace("finger_", "finger")
                )
                c = by_slot[spec, k, slot]
                if c["id"] != item:
                    raise ValueError("wrong variant item")
                chosen.append((slot, item, c["change"]))
            common = {k: c[k] for k in ("spec", "player", "args", "seed")}
            jobs[(spec, ())] = dict(common, changes=[], expected=[])
            job = (spec, tuple(chosen), tuple(r.get("retainedIds", [])))
            jobs[job] = dict(
                common,
                changes=[s for _, _, s in chosen],
                expected=[(slot, item, r["setId"]) for slot, item, _ in chosen]
                + [(None, i, r["setId"]) for i in r.get("retainedIds", [])],
            )
            links[key].append(job)
    if len(links) != 1000 or len(jobs) != 1016:
        raise ValueError("incomplete receipts")
    return jobs, links, a, b


def measure(binary, actors, job, **options):
    actor = simulate(binary, actors, job, **options)
    for slot, item, set_id in job["expected"]:
        if slot is None:
            continue
        worn = actor["gear"][
            {"wrist": "wrists", "shoulder": "shoulders"}.get(slot, slot)
        ]
        if (
            worn["id"] != item
            or worn["set_id"] != set_id
            or worn["unknown_bonus_count"]
        ):
            raise ValueError("mismatched simulated item")
    if any(slot is None for slot, _, _ in job["expected"]):
        set_id = job["expected"][0][2]
        actual = {
            item["id"]
            for item in actor["gear"].values()
            if item.get("set_id") == set_id and not item["unknown_bonus_count"]
        }
        expected = {i for _, i, _ in job["expected"]}
        if actual != expected:
            raise ValueError("mismatched retained set members")
    return actor["collected_data"]["dps"]["mean"]


def summarize(links, a, b, scores, report):
    totals = Counter()
    by_actor = defaultdict(Counter)
    details = []
    for key, row in sorted(a.items()):
        name, realm, set_id, count, spell = key
        region, spec = name.split(".")
        counts = by_actor[region, realm, spec]
        counts["thresholds"] += 1
        if key not in links:
            continue
        one, two = links[key]
        base = scores[(spec, ())]
        x, y = scores[one], scores[two]
        u, v = (x / base - 1) * 100, (y / base - 1) * 100
        delta = abs(u - v)
        counts.update(
            receipts=1,
            lost=int(bool(row["lost"])),
            tied=int(one != two),
            lost_diff=int(set(row["lost"]) != set(b[key]["lost"])),
            positive=int(u > 0),
            alternate_positive=int(v > 0),
            higher_alternate=int(y > x),
            higher_primary=int(x > y),
        )
        details.append((name, realm, set_id, count, spell, base, u, v, delta))
    fields = "thresholds receipts lost tied lost_diff positive alternate_positive higher_alternate higher_primary".split()
    with report.open("w") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["snapshot", "realm", "spec", *fields])
        for k, r in sorted(by_actor.items()):
            totals.update(r)
            writer.writerow([*k, *[r[n] for n in fields]])
    print(totals)
    print("largest difference in percentage points", max(details, key=lambda r: r[-1]))
    print("best primary", max(details, key=lambda r: r[6]))
    print("best alternate", max(details, key=lambda r: r[7]))


def run(binary, actors, first, second, output, workers, report, confirm):
    build = digest(binary)
    if build != "94751ab5d42ee428ff4f30b34d45e4c7b0a06dad50d7934bb02ca7710fdab7a0":
        raise ValueError("expected M51")
    jobs, links, a, b = selection(actors, first, second)
    if confirm:
        key = ("eu-20261225-0622.affliction-warlock", 1925, 944, 2, 94744)
        matchup = [jobs[k] for k in [("affliction-warlock", ()), *links[key]]]
        with ThreadPoolExecutor(max_workers=workers) as pool:
            base, left, right = pool.map(
                lambda job: measure(binary, actors, job, iterations=2000, seed=71317),
                matchup,
            )
        print(
            "confirmed",
            base,
            left,
            right,
            100 * (left / base - 1),
            100 * (right / base - 1),
            100 * (right - left) / base,
        )
        return
    output.mkdir(exist_ok=True)
    print(len(jobs), len(links))

    def score(job):
        proof = sha256(json.dumps([build, job], sort_keys=True).encode()).hexdigest()
        path = output / (proof + ".json")
        if not path.exists():
            value = measure(binary, actors, job)
            temp = path.with_suffix(".tmp")
            temp.write_text(json.dumps(dict(proof=proof, dps=value)))
            temp.replace(path)
        row = json.loads(path.read_bytes())
        if row["proof"] != proof or not 0 < row["dps"] < float("inf"):
            raise ValueError("invalid cache")
        return row["dps"]

    scores = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        tasks = {pool.submit(score, job): k for k, job in jobs.items()}
        try:
            for n, f in enumerate(as_completed(tasks), 1):
                scores[tasks[f]] = f.result()
                if n % 50 == 0 or n == len(tasks):
                    print(n)
        except BaseException:
            for f in tasks:
                f.cancel()
            raise
    summarize(links, a, b, scores, report)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("binary", "actors", "first", "second", "output"):
        p.add_argument(arg, type=lambda s: Path(s).resolve())
    p.add_argument("--report", type=Path, required=True)
    p.add_argument("--confirm", action="store_true")
    p.add_argument("--workers", type=int, default=3)
    run(**vars(p.parse_args()))
