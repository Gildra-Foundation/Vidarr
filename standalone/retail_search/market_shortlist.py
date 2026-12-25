"""Audit top five on the original M59 purchases or the larger affordable set stream."""

import argparse
from collections import defaultdict
import csv
from functools import lru_cache
import json
import math
from pathlib import Path
from .legacy_effect import cases
from .market_owned import actors, profile
from .market_thresholds import audit, cached, job_for, proof, receipts
from .market_set_combat import read


def prepare(folder, answers):
    builds = {a["spec"]: a for a in actors()}
    selected = set()
    for _, row in receipts(folder / "rust.candidates.jsonl"):
        selected.update((row["name"], p[2]) for p in row["purchases"])
    market = {}
    with answers.open() as f:
        for line in f:
            spec, name, key, tail = line.split(maxsplit=3)
            if (name, key) not in selected:
                continue
            columns = tail.split()
            if (
                columns[0] != "stats"
                or int(spec) != builds[name.split(".")[1]]["id"]
                or (name, key) in market
            ):
                raise ValueError("unresolved or duplicated market item")
            market[name, key] = tuple(map(int, columns[8:54]))
    if set(market) != selected:
        raise ValueError("missing market item")
    gear = defaultdict(dict)
    with (folder / "coated.txt").open() as f:
        for line in f:
            fields = line.split()
            name, slot = fields[1:3]
            if (
                slot in gear[name]
                or fields[3] != "stats"
                or int(fields[0]) != builds[name]["id"]
            ):
                raise ValueError("invalid owned item")
            gear[name][slot] = tuple(map(int, fields[11:57]))
    for spec, a in builds.items():
        if set(gear[spec]) != {r["slot"]["type"] for r in a["equipment"]}:
            raise ValueError("incomplete loadout")
    previous = None
    with (folder / "scores.in").open("w") as out:
        for _, row in receipts(folder / "rust.candidates.jsonl"):
            spec = row["name"].split(".")[1]
            if previous != spec:
                previous = spec
                print(profile(builds[spec]), file=out)
                base = list(map(sum, zip(*gear[spec].values(), strict=True)))
                print("trial", *base, file=out)
            totals = base.copy()
            for slot, _, key, *_ in row["purchases"]:
                for i, (new, old) in enumerate(
                    zip(market[row["name"], key], gear[spec][slot], strict=True)
                ):
                    totals[i] += new - old
            print("trial", *totals, file=out)


def priority(row, score):
    return -score, row["total"], tuple(sorted((p[0], p[2]) for p in row["purchases"]))


class Shortlist:
    """Only proposal keys and priorities decide which five reach SimC."""

    def __init__(self):
        self.items = []

    def offer(self, row, ratio):
        if not math.isfinite(ratio) or ratio <= 0:
            raise ValueError("unscored candidate requires full simulation")
        key = priority(row, ratio)
        for i, (current, _) in enumerate(self.items):
            if key[2] == current[2]:
                if current[0] != key[0]:
                    raise ValueError("inconsistent scores for identical gear")
                if current <= key:
                    return
                self.items.pop(i)
                break
        if len(self.items) < 5 or key < self.items[-1][0]:
            self.items.append((key, row))
            self.items.sort(key=lambda item: item[0])
            del self.items[5:]


class DiverseShortlist:
    """Reserve places for distinct item/slot combinations, then fill by score.

    Keep at most five leaders and the overall five. Variants remain eligible
    for full verification even when they lose the representative slot.
    """

    def __init__(self):
        self.overall = Shortlist()
        self.leaders = {}

    def offer(self, row, ratio):
        self.overall.offer(row, ratio)
        family = tuple(sorted((p[0], p[1]) for p in row["purchases"]))
        key = priority(row, ratio)
        if family in self.leaders and self.leaders[family][0] <= key:
            return
        self.leaders[family] = key, row
        if len(self.leaders) > 5:
            del self.leaders[max(self.leaders, key=lambda k: self.leaders[k][0])]

    @property
    def items(self):
        chosen = list(self.leaders.values())
        seen = {key[2] for key, _ in chosen}
        for key, row in self.overall.items:
            if len(chosen) == 5:
                break
            if key[2] not in seen:
                chosen.append((key, row))
        return sorted(chosen, key=lambda x: x[0])


def scored(folder, scores=None):
    previous = None
    with (scores or folder / "scores.txt").open() as f:
        for key, row in receipts(folder / "rust.candidates.jsonl"):
            spec = row["name"].split(".")[1]
            if spec != previous:
                static_base = float(next(f))
                previous = spec
            ratio = float(next(f)) / static_base
            if not 0 < ratio < math.inf:
                raise ValueError("invalid score")
            yield key, row, ratio
        if next(f, None):
            raise ValueError("trailing scores")


def select(folder, output, diverse=False, scores=None):
    # No target purchase DPS is used in selection.
    groups = defaultdict(DiverseShortlist if diverse else Shortlist)
    for key, row, ratio in scored(folder, scores):
        groups[key[:2]].offer(row, ratio)
    with output.open("w") as out:
        for (name, realm), group in sorted(groups.items()):
            print(
                json.dumps(
                    dict(
                        name=name,
                        realm=realm,
                        includeBaseline=True,
                        requiresFullSimulation=True,
                        proposals=[row for _, row in group.items],
                    ),
                    separators=(",", ":"),
                ),
                file=out,
            )


class Comparison:
    def __init__(self, diverse=False):
        self.shortlist = DiverseShortlist() if diverse else Shortlist()
        self.best = self.n = self.absolute = self.maximum = 0

    def add(self, row, ratio, actual, base):
        self.shortlist.offer(row, ratio)
        self.n += 1
        self.best = max(self.best, actual)
        error = 100 * abs(ratio - actual / base)
        self.absolute += error
        self.maximum = max(self.maximum, error)

    def evaluate(self, base, verify):
        retained = max(verify(row) for _, row in self.shortlist.items)
        return [
            self.n,
            int(retained == self.best),
            int(max(retained, base) == max(self.best, base)),
            100 * (max(self.best, base) - max(retained, base)) / base,
            100 * (self.best / base - 1),
            100 * (retained / base - 1),
            self.absolute / self.n,
            self.maximum,
        ]


def combat_key(job):
    # Ignore auction, realm, price and receipt assertions when testing overlap.
    return job["spec"], tuple(job["changes"])


def observed(folder, minima, by_slot):
    seen = set()
    for key, row in receipts(folder / "rust.candidates.jsonl"):
        if row["total"] == minima[key]:
            parts = row["purchases"]
            for bundle in [parts, *([p] for p in parts)]:
                seen.add(combat_key(job_for(by_slot, row, bundle)))
    return seen


def report(folder, root, cache, output, mode, diverse=False, scores=None):
    minima, requests = audit(folder)
    by_slot = {
        (c["spec"], c["key"], c["slot"]): c for c in cases(root, requests.values())
    }

    @lru_cache(maxsize=16384)
    def score(token):
        return cached(cache / (token + ".json"), token)

    groups = defaultdict(lambda: Comparison(diverse))
    bases = {}
    original = set()
    for version in ("native", "rust"):
        for key, row in read(folder / (version + ".sets.jsonl")).items():
            if row["total"] is not None:
                original.add(
                    (key, tuple(sorted(p[2] + p[0] for p in row["purchases"])))
                )

    def verify(row):
        return score(proof(job_for(by_slot, row, row["purchases"])))

    seen = observed(folder, minima, by_slot) if mode == "unseen" else set()
    for key, row, ratio in scored(folder, scores):
        if mode not in ("all", "unseen") and row["total"] != minima[key]:
            continue
        if (
            mode == "original"
            and (key, tuple(sorted(p[2] + p[0] for p in row["purchases"])))
            not in original
        ):
            continue
        job = job_for(by_slot, row, row["purchases"])
        if combat_key(job) in seen:
            continue
        spec = job["spec"]
        base = score(proof(dict(job, changes=[], expected=[])))
        if bases.setdefault(spec, base) != base:
            raise ValueError("different baseline")
        if mode == "components":
            ratio = math.prod(
                score(proof(job_for(by_slot, row, [p]))) / base
                for p in row["purchases"]
            )
        groups[key[:2]].add(row, ratio, score(proof(job)), base)
    stats = []
    with output.open("w") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(
            "snapshot spec realm candidates top5 with_base loss_pp winner_pp finalist_pp mae_pp max_error_pp".split()
        )
        for (name, realm), options in sorted(groups.items()):
            region, spec = name.split(".")
            result = options.evaluate(bases[spec], verify)
            stats.append(result)
            writer.writerow([region, spec, realm, *[round(x, 7) for x in result]])
    total = sum(x[0] for x in stats)
    if (
        len(groups) != (167 if mode == "unseen" else 182)
        or total
        != {
            "original": 1101,
            "minimum": 2965,
            "components": 2965,
            "all": 54727,
            "unseen": 50114,
        }[mode]
    ):
        raise ValueError("incomplete comparison")
    print(
        mode,
        total,
        "mae_pp",
        sum(x[0] * x[6] for x in stats) / total,
        "max_error_pp",
        max(x[-1] for x in stats),
    )
    for sample in (stats, [x for x in stats if x[0] > 5]):
        print(
            len(sample),
            "hits",
            sum(x[1] for x in sample),
            "with base",
            sum(x[2] for x in sample),
            "max loss",
            max(x[3] for x in sample),
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    commands = p.add_subparsers(required=True)
    for fn, fields in (
        (prepare, ["folder", "answers"]),
        (select, ["folder", "output"]),
        (report, ["folder", "root", "cache", "output"]),
    ):
        cmd = commands.add_parser(fn.__name__)
        for key in fields:
            cmd.add_argument(key, type=lambda s: Path(s).resolve())
        if fn in (select, report):
            cmd.add_argument("--diverse", action="store_true")
            cmd.add_argument("--scores", type=Path)
        if fn == report:
            cmd.add_argument(
                "--mode",
                choices=("minimum", "original", "all", "components", "unseen"),
                default="minimum",
            )
        cmd.set_defaults(fn=fn)
    opts = vars(p.parse_args())
    opts.pop("fn")(**opts)
