"""Audit the local-only Midnight exception against both captured region catalogs."""

import argparse
import gzip
import json
from pathlib import Path
import re
import subprocess
import sys
from hashlib import sha256

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "standalone"))
from retail_search.ring_upgrades import PROFILES
from retail_search.simc_live import simulate_report, check_report

REVISION = "18428cd3902412abc8ee274d19567d603e674e66"
SNAPSHOTS = ("eu-20261225-0022", "us-20261225-0018")


def controls(source):
    if (
        subprocess.check_output(
            ["git", "-C", source, "rev-parse", "HEAD"], text=True
        ).strip()
        != REVISION
    ):
        raise ValueError("unexpected SimC revision")
    # Read the base level and requirement independently of the patched loader.
    pattern = re.compile(
        r'^  \{ ".*", (\d+), [^,]+, [^,]+, [^,]+, (\d+), (\d+), \d+, \d+, \d+, 12, 4, 0,'
    )
    with (source / "engine/dbc/generated/item_data.inc").open() as f:
        dbc = {
            int(m[1]): (int(m[2]), int(m[3]))
            for line in f
            if (m := pattern.match(line))
        }
    templates = {}
    for snapshot in SNAPSHOTS:
        directory = ROOT / "apps/web/tests/auction/completion/fixtures" / snapshot
        requirements = json.loads(
            gzip.decompress((directory / "requirements.json.gz").read_bytes())
        )
        manifest = json.loads((directory / "manifest.json").read_bytes())
        if requirements["sources"] != [
            f["sha256"] for f in manifest["files"] if f["id"]
        ]:
            raise ValueError("catalog mismatch")
        index = requirements["fields"].index("ExpansionID")
        for r in json.loads(
            (directory / "trinkets/trinket.references.json").read_bytes()
        ):
            o = r["offer"]
            item = o["itemId"]
            if o["bonusIds"] or o["modifiers"] or o["contextId"] or item not in dbc:
                continue
            a, b = requirements["items"][str(item)]
            if (
                not a
                or a != b
                or str(a[index]) != "11"
                or dbc[item] != (r["itemLevel"], r["requiredLevel"])
            ):
                continue
            stats = {s["type"]: s["value"] for s in r["stats"]}
            if (
                set(stats) == {"AGILITY", "STRENGTH", "INTELLECT"}
                and len(set(stats.values())) == 1
            ):
                field = "stragiint"
            elif set(stats) == {"AGILITY"}:
                field = "agility"
            else:
                raise ValueError(f"unverified stat layout for {item}")
            proof = (*dbc[item], field, stats["AGILITY"])
            if templates.setdefault(item, proof) != proof:
                raise ValueError(f"conflicting controls for {item}")
    rows = re.findall(
        r"d.id == (\d+) && d.level == (\d+) && d.req_level == (\d+)",
        Path(__file__).with_name("modern-base.patch").read_text(),
    )
    if not templates or [tuple(map(int, row)) for row in rows] != sorted(
        (k, *v[:2]) for k, v in templates.items()
    ):
        raise ValueError(f"review patch for verified templates {templates}")
    return templates


def audit(source, before, after):
    templates = controls(source)
    print("verified templates", templates, flush=True)
    if not after:
        return
    for spec, (name, digest) in PROFILES.items():
        profile = source / "profiles/MID2" / name
        if sha256(profile.read_bytes()).hexdigest() != digest:
            raise ValueError("profile drift")

        def measure(binary, item, suffix=""):
            data = simulate_report(
                binary,
                profile,
                {"trinket1": f",id={item},source=local{suffix}"},
                100,
                34001,
            )
            score = check_report(data, spec, {}, 100, 34001, 120)
            gear = data["sim"]["players"][0]["gear"]["trinket1"]
            if gear["id"] != item:
                raise ValueError("wrong host")
            return score, gear

        for item, (level, required, field, expected) in templates.items():
            score, gear = measure(after, item)
            if (gear["ilevel"], gear.get(field)) != (
                level,
                expected,
            ) or "ilevel=" in gear["encoded_item"]:
                raise ValueError((item, gear))
            if before:
                _, old = measure(before, item)
                control, _ = measure(before, item, f",ilevel={level}")
                if old["ilevel"] == level or score != control:
                    raise ValueError(f"failed independent level check for {item}")
        if before:
            # Legacy, explicit scaling, and non-base controls must be unchanged.
            for item, suffix in [
                (1713, ""),
                (118601, ""),
                (245855, ",bonus_id=13669"),
                (245855, ",content_tuning=3615"),
                (245855, ",drop_level=90"),
            ]:
                if measure(before, item, suffix) != measure(after, item, suffix):
                    raise ValueError((spec, item, suffix))
        print("verified combat", spec, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("source", type=Path)
    p.add_argument("--before")
    p.add_argument("--after")
    args = p.parse_args()
    audit(args.source, args.before, args.after)
