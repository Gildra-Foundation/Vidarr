"""Reconstruct both level hypotheses from external tables, without SimC tables or fitted item levels."""

import argparse
import base64
from collections import Counter
import csv
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
import zlib

from .fury_levels_m92_sources import BUILDS, SOURCE, OFFICIAL, TSM, checked, lots
from .market_equipment import FIXTURES
from .fury90_market_levels import write_disputes

DIGEST = "84d3a13857ab87fa9e62b0dbf7bffc3289eb07e937fec90817c40f58f3045e91"
OFFICIAL_SHA = "4807b13aa19d344f30dab53b56b9330718910da8267a581f78b2825a43e3810d"
PREVIEWS = {
    "eu-20261225-0622": "38c6f3c84685a97f0d24c2a4f5d520971aa91c0136b31792d89fab1447177fca",
    "eu-20261225-0022": "240e49e1d939b4a83cffa55023e7279571eebfc92963e7d12ea7f78227765e66",
    "us-20261225-0018": "38f783cb868d20f2d3817466a18b8396ad938aa8f74e61030c0d9e700adb79c6",
}


def previews():
    out = {}
    for snap, digest in PREVIEWS.items():
        path = FIXTURES / snap / "trinkets/trinket.references.json"
        for record in json.loads(checked(path, digest)):
            c = record["offer"]
            if not (c["contextId"] or c["bonusIds"] or c["modifiers"]):
                key = snap[:2], c["itemId"]
                ref = record["itemLevel"], record["requiredLevel"]
                if out.setdefault(key, ref) != ref:
                    raise ValueError("conflicting base previews")
    return out


def addons(inputs):
    import cbor2
    from .market_drop_check import BUILDS as versions

    for version, revision, digest in versions:
        root = inputs / revision
        source = (root / "Data.lua").read_bytes()
        if (
            sha256((root / "LibBonusId.lua").read_bytes() + source).hexdigest()
            != digest
        ):
            raise ValueError("unverified addon")
        encoded = re.search(rb'local DATA = "([^"]+)"', source)[1]
        db = cbor2.loads(zlib.decompress(base64.b64decode(encoded), -15))
        if db["build"] != version:
            raise ValueError("unexpected build")
        yield db


def curve(points, n):
    """Integer knots, positive half-up rounding, first exact knot wins."""
    if n <= points[0][0]:
        return points[0][1]
    for (a, b), (c, d) in zip(points, points[1:]):
        if n <= c:
            return b + (2 * (n - a) * (d - b) + c - a) // (2 * (c - a))
    return points[-1][1]


@dataclass(frozen=True)
class Result:
    rule: str
    modeled: int
    alternative: int
    cap: int = 0


def operations(ids, db):
    # Only the order and effects observed in these archived versions.
    groups = {}
    for i in sorted(ids):
        b = str(i)
        redirect = db["rules"].get(b, {}).get("redirect")
        if redirect:
            if [x[1] for x in db["types"][b] if x[0] == 50] != [redirect]:
                raise ValueError("redirect disagreement")
            b = str(redirect)
        for kind, a, _, _, _ in db["types"][b]:
            if kind in (1, 13, 42, 49, 51, 52):
                groups.setdefault(kind, []).append((int(b), db["rules"][b], a))
            elif kind not in (0, 2, 3, 4, 5, 6, 7, 9, 10, 12, 26, 27, 47):
                raise ValueError("unknown bonus type")
    return groups


def reconstruct(r, db, lib):
    """No observed SimC or addon level is read inside this calculation."""
    ids = r["change"]["bonusIds"]
    points = db["curves"]

    def squish(n):
        return curve(points["92181"], n)

    if not ids:
        if r["change"]["contextId"] or r["change"]["modifiers"]:
            raise ValueError("not a bare template")
        raw, era, required, player, offset = db["bare"][str(r["item"])]
        if player or offset or required != r["required"] or era not in (0, 2):
            raise ValueError("unverified template")
        return Result("era", squish(raw) if era == 0 else raw, raw)
    groups = operations(ids, db)
    if groups.keys() == {51}:
        if not r["drop"] or not r["tuning"]:
            raise ValueError("missing explicit drop or cap")
        cap = db["tuning"][str(r["tuning"])]
        if cap <= 0:
            raise ValueError("missing tuning cap")
        rules = groups[51]
        for b, _, _ in rules:
            if lib[b].get("contentTuningDefaultOnly") is not True:
                raise ValueError("unexpected explicit drop behavior")
        # A redirect with equal priority competes with the direct bonus.
        last = rules[-1][1]["drop"]
        selected = min(rules, key=lambda x: x[1]["drop"]["priority"])[1]["drop"]

        def scaled(rule, n):
            return curve(points[str(rule["curveId"])], n) + rule["offset"]

        return Result(
            "cap" if last == selected else "priority",
            scaled(last, min(cap, r["drop"])),
            scaled(selected, r["drop"]),
            cap,
        )
    if 49 in groups and groups.keys() <= {1, 49, 52}:
        # A fixed level replaces earlier additive bonuses. Check the original
        # default and offset independently against the Raidbots total.
        for b, rule, _ in groups[49]:
            op = lib[b]
            if (
                op["defaultLevel"] + op["offset"] != rule["fixed"]["amount"]
                or rule["fixed"]["squishEra"] != 0
            ):
                raise ValueError("inconsistent fixed level")
        chosen = lib[groups[49][-1][0]]
        model = squish(chosen["defaultLevel"]) + chosen["offset"]
        # The addon sorts after following redirects, before resolving ties.
        other = max(groups[49], key=lambda x: x[0])[1]["fixed"]["amount"]
        for b, rule, amount in groups.get(52, []):
            if rule["offset"]["amount"] != amount:
                raise ValueError("craft offset disagreement")
            model += amount
            other += lib[b]["amount"]
        return Result("craft" if 52 in groups else "fixed", model, other)
    if 13 in groups and groups.keys() <= {13, 42}:
        ((b, rule, _),) = groups[13]
        pts = points[str(rule["curve"])]
        n = r["drop"]
        if not n:
            raise ValueError("missing curve input")
        if 42 in groups:
            ((_, fixed, amt),) = groups[42]
            if fixed["fixed"]["amount"] != amt:
                raise ValueError("legacy override disagreement")
            return Result("override", squish(amt), squish(curve(pts, n)))
        cap = db["tuning"].get(str(r["tuning"]), 0)
        if cap:
            return Result(
                "legacyCap", squish(curve(pts, n)), squish(curve(pts, min(cap, n))), cap
            )
        # LibBonusId retains only one value per input in its keyed Lua curve.
        values = [y for x, y in pts if x == n]
        if len(values) != 2:
            raise ValueError("missing duplicate curve key")
        return Result("duplicate", squish(values[0]), squish(values[-1]))
    raise ValueError("unsupported operation mix")


def fixed_preview(r, db, official):
    """Match the level-setting bonus only. Never assert full variant identity."""
    card = official.get(str(r["item"]))
    if not card or r["drop"]:
        return None
    archived = operations(r["change"]["bonusIds"], db)
    control = operations(card["bonusIds"], db)
    if control.keys() != {49} or archived.get(49) != control[49]:
        return None
    return card["level"]


def evidence(r, sources, libs, api, official):
    left, right = [
        reconstruct(r, sources[v], lib["bonuses"]) for v, lib in zip(BUILDS, libs)
    ]
    if left.rule == "era":
        if (left.modeled, right.modeled, right.modeled) != tuple(r[k] for k in TSM):
            raise ValueError("template build mismatch")
        ref = api.get((r["snapshot"][:2], r["item"]))
        if ref and ref != (right.modeled, r["required"]):
            raise ValueError("preview disagreement")
        rule = "preview" if ref else "era"
        predicted = ref[0] if ref else left.modeled
        alternative = right.modeled
    else:
        latest = reconstruct(r, sources[BUILDS[-1]], libs[-1]["bonuses"])
        if (
            left != right
            or right != latest
            or {r[k] for k in TSM} != {left.alternative}
        ):
            raise ValueError(("addon mismatch", r["item"], left, right, latest))
        rule = left.rule
        predicted, alternative = left.modeled, left.alternative
    if predicted != r["native"]:
        raise ValueError(("M70 mismatch", r["item"], predicted, r["native"]))
    return dict(
        snapshot=r["snapshot"],
        realm=r["realm"],
        auction=r["auction"],
        slayer=int(r["slayer"]),
        item=r["item"],
        rule=rule,
        drop=r["drop"] or None,
        cap=left.cap or None,
        required=r["required"],
        native=r["native"],
        **{k: r[k] for k in TSM},
        external69587=left.modeled,
        external70783=right.modeled,
        alternative=alternative,
        fixedBasePreview=fixed_preview(r, sources[BUILDS[0]], official),
    )


def run(raw, inputs, out):
    sources = json.loads(checked(SOURCE, DIGEST))
    libs = list(addons(inputs))
    api = previews()
    official = json.loads(checked(OFFICIAL, OFFICIAL_SHA))
    rows = [evidence(r, sources, libs, api, official) for r in lots(raw)]
    write_disputes(out / "lots.csv.gz", rows)
    summary = []
    for rule in sorted({r["rule"] for r in rows}):
        rr = [r for r in rows if r["rule"] == rule]
        summary.append(
            dict(
                rule=rule,
                thane=len(rr),
                slayer=sum(r["slayer"] for r in rr),
                fixedBasePreview=sum(r["fixedBasePreview"] is not None for r in rr),
                missingDrop=sum(not r["drop"] for r in rr),
                maxM70=max(r["native"] for r in rr),
                maxAddon=max(max(r[k] for k in TSM) for r in rr),
                maxGap=max(abs(r["native"] - r[k]) for r in rr for k in TSM),
            )
        )
    with (out / "levels.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=summary[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(summary)
    print(Counter(r["rule"] for r in rows))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("raw", "inputs", "out"):
        p.add_argument(name, type=Path)
    run(**vars(p.parse_args()))
