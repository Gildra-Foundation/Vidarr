"""M77. Guard bare Fury swaps against unmodelled effects on incoming items.

Use pre-combat M49/M51 metadata for effect presence only. It predates M69
level corrections. Empty sockets are counted, never filled. This guard makes
no claim about oil eligibility, enchants, gems or final loadout compatibility.
"""

import argparse
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path

from .fury_report import write
from .fury_screen import offers
from .market_metadata import page_status
from .ring_replay import encode

M49 = "80d428d61c4efb7682dcd837cafd98c64f597a20d87bed8d6e2e9ecb75b52392"
M51 = "94751ab5d42ee428ff4f30b34d45e4c7b0a06dad50d7934bb02ca7710fdab7a0"
UNKNOWN = "unknown_metadata"


@dataclass(frozen=True)
class Variant:
    item: int
    encoded: str
    sockets: int | None
    reason: str | None


def pages(folder, name, build):
    raw = (folder / (name + ".input.json")).read_bytes()
    plan = json.loads(raw)
    if plan["spec"] != "fury-warrior" or plan["characterLevel"] != 90:
        raise ValueError("unexpected Fury metadata scope")
    source = sha256(raw).hexdigest()
    variants = plan["variants"]
    found = {}

    def record(req, row, status):
        key = req["key"]
        if key in found:
            raise ValueError("ambiguous Fury metadata key")
        found[key] = (req, row if status == "native_resolved" else None)

    for i in range(0, len(variants), 64):
        page_status(
            folder / (name + ".pages") / f"{i:05d}.json",
            variants[i : i + 64],
            source,
            build,
            False,
            "",
            record,
            raw_version=2 if build == M51 else None,
        )
    return found


def reason(row, probe):
    # Only an explicit nativeNoItemEffects flag proves a bare item is clean.
    if not row or not probe:
        return UNKNOWN
    if (
        row.get("nativeNoItemEffects") is True
        and probe.get("nativeNoItemEffects") is True
    ):
        if "nativeItemEffectsV1" in row or "nativeItemEffectsV1" in probe:
            return UNKNOWN
        return None
    effects = probe.get("nativeItemEffectsV1") or {}
    if effects.get("handlers"):
        return "native_handler"
    if effects.get("spells"):
        return "native_spell"
    return UNKNOWN


def catalog(root):
    index = {}
    for snapshot in ("eu-20261225-0622", "us-20261225-0018"):
        name = snapshot + ".fury-warrior"
        base = pages(root / "m49/catalog", name, M49)
        probes = pages(root / "m51/probes", name, M51)
        for key, (req, row) in base.items():
            probe_req, probe = probes.get(key, (req, row))
            if req != probe_req:
                raise ValueError("probe does not match auction variant")
            change = req["change"]
            sockets = row["enhancements"].get("socketCount") if row else None
            why = reason(row, probe)
            if type(sockets) is not int or not 0 <= sockets <= 3:
                sockets, why = None, UNKNOWN
            variant = Variant(change["itemId"], encode(change), sockets, why)
            for realm, _ in req["lots"]:
                if (realm, key) in index:
                    raise ValueError("ambiguous auction origin")
                index[realm, key] = variant
        if probes.keys() - base.keys():
            raise ValueError("unmatched Fury probes")
    return index


def inspect(root, candidates):
    index = catalog(root)
    for cmd, (realm, key, _, slot, item, *_rest) in candidates:
        v = index.get((realm, key))
        if v is None:
            yield cmd, item, None, UNKNOWN
            continue
        target = (
            slot.lower().replace("finger_", "finger").replace("trinket_", "trinket")
        )
        value = (
            v.encoded.removeprefix("gildra_candidate")
            if target.startswith("trinket")
            else v.encoded
        )
        if v.item != item or cmd != f"{target}={value}":
            raise ValueError("mismatched Fury swap command")
        yield cmd, item, v.sockets, v.reason


def merge(rows):
    # A clean alias must never clear a fallback from another market.
    reasons = {}
    for cmd, _, _, why in rows:
        group = reasons.setdefault(cmd, set())
        if why:
            group.add(why)
    return {cmd: tuple(sorted(group)) for cmd, group in reasons.items()}


def coverage(root: Path, candidates) -> dict[str, tuple[str, ...]]:
    """One entry per SimC command. Route every nonempty tuple to native combat."""
    return merge(inspect(root, candidates))


def report(rows):
    reasons = merge(rows)
    for label in (
        "all",
        "no_item_effects",
        "fallback",
        "native_handler",
        "native_spell",
        UNKNOWN,
    ):
        subset = [
            (cmd, item, sockets)
            for cmd, item, sockets, why in rows
            if label == "all"
            or label == why
            or label == ("fallback" if reasons[cmd] else "no_item_effects")
        ]
        yield dict(
            group=label,
            rows=len(subset),
            commands=len({r[0] for r in subset}),
            item_ids=len({r[1] for r in subset}),
            rows_with_sockets=sum(bool(r[2]) for r in subset),
            socket_positions=sum(r[2] or 0 for r in subset),
            unknown_sockets=sum(r[2] is None for r in subset),
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    candidates = offers(args.root / "m49/catalog", args.root / "m62/staged/rust.jsonl")
    write(args.output, list(report(list(inspect(args.root, candidates)))))
