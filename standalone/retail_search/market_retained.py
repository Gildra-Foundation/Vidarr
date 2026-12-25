"""Audit surviving M62 set members against native HTML set bonuses and JSON gear."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import csv
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from .market_equipment import FIXTURES
from .market_equipment_audit import DONORS, group
from .market_owned import actors
from .legacy_effect import cases
from .market_thresholds import job_for, BUILD, proof
from .market_effects import digest


def enabled(html):
    if html.count("<th>Set Bonus</th>") > 1 or "</html>" not in html:
        raise ValueError("unexpected HTML actor report")
    if "<th>Set Bonus</th>" not in html:
        return set()
    body = html.split("<th>Set Bonus</th>", 1)[1].split("</table>", 1)[0]
    rows = [line for line in body.splitlines() if re.search(r"\(\d+pc\)</li>", line)]
    result = set()
    for line in rows:
        match = re.search(r"/spell=(\d+)", line)
        if not match:
            raise ValueError("unidentified native set bonus")
        result.add(int(match[1]))
    if not result or len(result) != len(rows):
        raise ValueError("ambiguous native bonuses")
    return result


def state(gear, db, spec):
    members = defaultdict(set)
    for i in gear.values():
        key = db["equipped"][str(i)][4]
        if key:
            members[key].add(i)
    active = set()
    for k, ids in members.items():
        for count, spell, required, tree in db["spells"][str(k)]:
            if tree:
                raise ValueError("unsupported hero condition")
            if len(ids) >= count and required in (0, spec):
                active.add(spell)
    return tuple(sorted(i for ids in members.values() for i in ids)), tuple(
        sorted(active)
    )


def plan(source, root):
    db = json.loads((FIXTURES / "role-equipment-m57.json").read_bytes())
    roster = {r["spec"]: r for r in actors()}
    for name, id in [("holy-paladin", 65), ("mistweaver-monk", 270)]:
        roster[name] = dict(roster[DONORS[name]], id=id)
    gear = {
        s: {r["slot"]["type"]: r["item"]["id"] for r in a["equipment"]}
        for s, a in roster.items()
    }
    bases = {s: state(gear[s], db, a["id"])[1] for s, a in roster.items()}
    checks = {}
    counts = Counter()
    requests = {}
    with source.open() as f:
        for line in f:
            r = json.loads(line)
            region, spec, _ = group(r["name"], r["realm"], r)
            changed = {p[0] for p in r["purchases"]}
            if changed & {"MAIN_HAND", "OFF_HAND"} or len(changed) != len(
                r["purchases"]
            ):
                raise ValueError("review slot removal")
            remaining = {k: v for k, v in gear[spec].items() if k not in changed}
            members, active = state(remaining, db, roster[spec]["id"])
            lost = tuple(sorted(set(bases[spec]) - set(active)))
            if (
                lost != tuple(sorted(r["lost"]))
                or r["modelWarning"] != "set_bonus_unmodeled"
            ):
                raise ValueError("loss mismatch")
            key = spec, members, active, lost
            counts[key] += 1
            if key not in checks and spec not in DONORS:
                checks[key] = r
                for _, item, k, *_ in r["purchases"]:
                    requests[region, spec, k] = dict(
                        spec=spec, snapshot=region, key=k, itemId=item
                    )
    by = {(x["spec"], x["key"], x["slot"]): x for x in cases(root, requests.values())}
    jobs = {}
    for key, r in checks.items():
        spec = key[0]
        task = job_for(by, r, r["purchases"])
        jobs[spec, None] = dict(task, changes=[], expected=[])
        jobs[spec, key[1]] = task
    if sum(counts.values()) != 58944 or len(checks) != 815 or len(jobs) != 853:
        raise ValueError(
            ("incomplete sample", sum(counts.values()), len(checks), len(jobs))
        )
    return counts, bases, jobs


def sample(binary, actors, job, iterations=2):
    with TemporaryDirectory() as tmp:
        args = [
            f"iterations={iterations+1}" if s.startswith("iterations=") else s
            for s in job["args"][1:]
        ]
        cmd = [
            binary,
            actors / job["spec"] / "armory.simc",
            *job["changes"],
            *args,
            "html=trial.html",
            "seed=67143",
        ]
        p = subprocess.run(cmd, cwd=tmp, capture_output=True, timeout=90)
        if p.returncode:
            raise ValueError((job["spec"], p.stderr[-350:]))
        html = (Path(tmp) / "trial.html").read_text()
        data = json.loads((Path(tmp) / "report.json").read_bytes())
    if (
        data["git_revision"] != "18428cd"
        or data["sim"]["options"]["iterations"] != iterations + 1
    ):
        raise ValueError("wrong binary or trial")
    actor = data["sim"]["players"][0]
    if not actor["name"].startswith("DpsControl") or actor["level"] != 90:
        raise ValueError("wrong actor")
    gear = actor["gear"]
    for raw, id, expected in job["expected"]:
        item = gear[{"shoulder": "shoulders", "wrist": "wrists"}.get(raw, raw)]
        if item["id"] != id or item["set_id"] != expected:
            raise ValueError("wrong purchase")
    return (
        sorted(enabled(html)),
        [(i["id"], i["set_id"]) for i in gear.values() if i.get("set_id")],
        actor["collected_data"]["dps"],
    )


def run(binary, actors, source, cache, output):
    if digest(binary) != BUILD:
        raise ValueError("expected M51")
    counts, bases, jobs = plan(source, actors)
    cache.mkdir(exist_ok=True)

    def check(key):
        job = jobs[key]
        token = proof(dict(job, report="retained-html-v1", iterations=3, seed=67143))
        path = cache / (token + ".json")
        if not path.exists():
            spells, gear, _ = sample(binary, actors, job)
            temp = path.with_suffix(".tmp")
            temp.write_text(json.dumps(dict(token=token, spells=spells, gear=gear)))
            temp.replace(path)
        result = json.loads(path.read_bytes())
        if result["token"] != token:
            raise ValueError("cache mismatch")
        if key[1] is not None:
            owned = sorted(i for i, k in result["gear"] if k != job["expected"][0][2])
            if owned != list(key[1]):
                raise ValueError(("remaining member drift", key, owned))
        return result["spells"]

    print("jobs", len(jobs), flush=True)
    observed = {}
    with ThreadPoolExecutor(max_workers=2) as pool:
        for i, (k, v) in enumerate(zip(jobs, pool.map(check, jobs), strict=True), 1):
            observed[k] = v
            if i % 100 == 0:
                print(i, flush=True)
    with output.open("w") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(
            "spec owned_active remaining_active lost receipts states checked mismatches".split()
        )
        summary = defaultdict(Counter)
        for (spec, members, active, lost), n in counts.items():
            c = summary[spec, active, lost]
            c.update(receipts=n, states=1)
            if spec not in DONORS:
                match = observed[spec, None] == list(bases[spec]) and observed[
                    spec, members
                ] == list(active)
                c.update(checked=1, mismatches=int(not match))
                if not match:
                    print(
                        "mismatch",
                        spec,
                        bases[spec],
                        observed[spec, None],
                        active,
                        observed[spec, members],
                    )

        def ids(values):
            return "/".join(map(str, values))

        for (spec, active, lost), c in sorted(summary.items()):
            w.writerow(
                [
                    spec,
                    ids(bases[spec]),
                    ids(active),
                    ids(lost),
                    c["receipts"],
                    c["states"],
                    c["checked"],
                    c["mismatches"],
                ]
            )
        total = sum(summary.values(), Counter())
        print(total)
        if total["mismatches"]:
            raise ValueError("native set drift")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for field in ("binary", "actors", "source", "cache", "output"):
        p.add_argument(field, type=lambda s: Path(s).resolve())
    run(**vars(p.parse_args()))
