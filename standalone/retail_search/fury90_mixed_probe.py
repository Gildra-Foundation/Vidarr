"""Independent native checks of incoming jewelry permissions and observed stat deltas."""

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

from .fury90_enhanced_search import check_receipts
from .fury90_mixed_rules import permissions
from .fury90_gems import Choice, HOSTS, offers
from .fury90_gems_probe import probe
from .fury90_import import SLOTS
from .fury90_incoming import verify
from .fury90_inputs import markets, placements
from .fury90_mixed import CATALOG
from .fury90_screen import changes, check_gear, profile
from .fury_build import Native
from .fury_report import write


@dataclass(frozen=True)
class Host:
    slot: str
    key: str
    item: int
    level: int
    command: str
    choices: tuple


def catalog(run):
    data = (run / "m82/gems/incoming.json").read_bytes()
    if sha256(data).hexdigest() != CATALOG:
        raise ValueError("unverified incoming catalog")
    raw = json.loads(data)
    groups = [tuple(offers(g)) for g in raw["groups"]]
    result = {}
    for row, market in zip(markets(run), raw["markets"], strict=True):
        scope = row["snapshot"], row["realm"]
        if scope != (market["snapshot"], market["realm"]):
            raise ValueError("different equipment snapshot")
        variants = {
            (slot, c["key"]): c
            for c in row["candidates"]
            for slot in c["slots"]
            if slot in HOSTS
        }
        for slot, key, i in market["hosts"]:
            p = variants.pop((slot, key))
            if any(v.slot != slot for v in groups[i]):
                raise ValueError("permission for a different slot")
            cmd = dict(placements(p))[slot]
            result[(*scope, slot, key)] = Host(
                slot, key, p["equip"]["itemId"], p["level"], cmd, groups[i]
            )
        for slot, key, _ in market["gaps"]:
            variants.pop((slot, key))
        if variants:
            raise ValueError("missing placements")
    return result


def controls(hosts):
    # Markets can share a command only when the exact modifiers and the
    # native target slot agree. Prices never enter a stat-only probe.
    cases = defaultdict(dict)
    minimum = {}
    for h in hosts.values():
        selected = tuple(
            next(v for v in h.choices if v.kind == kind)
            for kind in ("gem", "enchant")
            if any(v.kind == kind for v in h.choices)
        )
        cases[h.command].setdefault(
            tuple(v.key for v in selected), (h, selected, "host")
        )
        for v in h.choices:
            key = v.kind, v.id, v.item
            if key not in minimum or minimum[key][0].level > h.level:
                minimum[key] = h, v
    for h, v in minimum.values():
        cases[h.command][v.key,] = (h, (v,), "lowest")
    return cases


def request(h, selected):
    return h.command + "".join(f",{v.kind}_id={v.id}" for v in selected)


def purchases(hosts, records):
    cases = defaultdict(dict)
    for plan in records:
        changed = {slot: key for slot, key, _, _ in plan["parts"]}
        if len(changed) != len(plan["parts"]):
            raise ValueError("duplicate purchased slot")
        chosen = defaultdict(list)
        for part in plan["enhancements"]:
            slot, kind, ident, item = part
            if slot in changed:
                chosen[slot].append((slot, kind, ident, item))
        if not chosen:
            raise ValueError("missing incoming enhancement")
        for slot, parts in chosen.items():
            h = hosts[(plan["snapshot"], plan["realm"], slot, changed[slot])]
            selected = {v.key: v for v in h.choices}
            if len({k[1] for k in parts}) != len(parts) or not all(
                k in selected for k in parts
            ):
                raise ValueError("invalid purchased enhancement")
            entries = tuple(selected[key] for key in parts)
            commands = [c for c in plan["commands"] if c.startswith(SLOTS[slot] + "=")]
            if commands != [request(h, entries)]:
                raise ValueError("different incoming command")
            cases[h.command][tuple(parts)] = (h, entries, "purchased")
            for v in entries:
                cases[h.command].setdefault((v.key,), (h, (v,), "isolated"))
    if not cases:
        raise ValueError("no mixed receipts")
    return cases


def measure(root, out, cases):
    binary = Native.ENCHANTS.executable(root)
    Native.ENCHANTS.verify(binary)
    actor = profile()
    (retained,) = probe(binary, out, actor, [Choice((), 0)])
    bare = {}
    jobs = []
    for entries in cases.values():
        h = next(iter(entries.values()))[0]
        jobs.append((h, (), "bare"))
        jobs.extend(e for e in entries.values() if e[1])
    print("native item commands", len(jobs), flush=True)
    for i in range(0, len(jobs), 48):
        page = jobs[i : i + 48]
        requests = [
            SimpleNamespace(commands=(request(h, selected),)) for h, selected, _ in page
        ]
        for (h, selected, stage), c, gear in zip(
            page, requests, probe(binary, out, actor, requests), strict=True
        ):
            slot = SLOTS[h.slot]
            item = gear[slot]
            issue = ""
            try:
                check_gear(gear, changes(c.commands, actor[1]), retained)
                if item["id"] != h.item or item["ilevel"] != h.level:
                    raise ValueError("different item or level")
                if selected:
                    verify({slot: bare[h.command]}, {slot: item}, Choice(selected, 0))
            except ValueError as exc:
                issue = str(exc)
            if not selected:
                bare[h.command] = item
            base = bare[h.command]
            delta = tuple(
                int(a - b)
                for a, b in zip(
                    item["gildra_applied_stats_v1"],
                    base["gildra_applied_stats_v1"],
                    strict=True,
                )
            )
            expected = Choice(selected, 0)
            yield dict(
                stage=stage,
                slot=h.slot,
                key=h.key,
                item=h.item,
                level=h.level,
                gem=next((v.id for v in selected if v.kind == "gem"), 0),
                enchant=next((v.id for v in selected if v.kind == "enchant"), 0),
                predicted="/".join(map(str, (expected.strength, *expected.ratings))),
                native="/".join(map(str, (delta[0], *delta[27:31]))),
                status=issue or "ok",
            )
        if i % 480 == 0:
            print("native checked", i + len(page), flush=True)


def run(root, session, out, stage, preflight=None):
    out.mkdir(exist_ok=True, parents=True)
    hosts = catalog(session)
    print("placements", len(hosts), flush=True)
    if stage == "permissions":
        audit = list(permissions(root, session, hosts))
        write(out / "permissions.csv", audit)
        print(
            "eligibility decisions",
            sum(r["tested"] for r in audit),
            "allowed",
            sum(r["given"] for r in audit),
        )
        if any(r["invalid"] or r["omitted"] for r in audit):
            raise ValueError("native target rule mismatch")
        return
    if stage == "hosts":
        cases = controls(hosts)
    else:
        if preflight is not None:
            data = preflight.read_bytes()
            stage = "preflight"
        else:
            check_receipts(session)
            data = (session / "picker/incoming.jsonl").read_bytes()
        print(stage, len(data.splitlines()), sha256(data).hexdigest(), flush=True)
        cases = purchases(hosts, map(json.loads, data.splitlines()))
    result = list(measure(root, out, cases))
    write(out / (stage + ".csv"), result)
    print(
        Counter(r["stage"] for r in result),
        Counter(r["status"] for r in result).most_common(10),
        flush=True,
    )
    if any(r["status"] != "ok" for r in result):
        raise ValueError("unverified native item changes, see report")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "session", "out"):
        p.add_argument(name, type=lambda s: Path(s).resolve())
    p.add_argument(
        "--stage", choices=("permissions", "hosts", "receipts"), required=True
    )
    p.add_argument(
        "--preflight",
        type=Path,
        help="provisional file without independent receipts, only for a dry run",
    )
    args = p.parse_args()
    if args.preflight and args.stage != "receipts":
        p.error("--preflight only supports --stage receipts")
    run(**vars(args))
