"""Reconcile M43 native item pages with M42 physical offers. No combat claims."""

import argparse
from collections import Counter
import csv
from hashlib import file_digest, sha256
import json
from pathlib import Path

COVERAGE = (
    Path(__file__).resolve().parents[2] / "docs/gildra-engine/market-role-m42.csv"
)
METADATA_ONLY = {"holy-paladin", "mistweaver-monk"}
ENGINE = "SimulationCraft 1210-01 · 18428cd"


def classify(request, result):
    if (
        result["key"] != request["key"]
        or result["itemId"] != request["change"]["itemId"]
    ):
        raise ValueError("variant identity mismatch")
    if result.get("error"):
        if result.get("itemLevel", 0) > 1000 or (
            result["error"] == "item_variant_unverified"
            and result.get("metadataVersion") == 3
            and result.get("itemLevel", 1) <= 0
        ):
            return "invalid_level"
        return "native_error"
    if (
        result.get("metadataVersion") != 3
        or not 1 <= result["itemLevel"] <= 1000
        or not 0 <= result["requiredLevel"] <= 90
    ):
        raise ValueError("invalid accepted metadata")
    if any(
        request[field] != result[field]
        for field in ("itemClassId", "itemSubclassId", "inventoryType")
    ):
        return "catalog_mismatch"
    enhancements = result["enhancements"]
    if enhancements["status"] != "verified":
        return "enhancements_unverified"
    if enhancements.get("requiredProfessionId"):
        return "profession_check"
    return "native_resolved"


def page_status(
    path, requests, source, build, partial, probe, visit=None, raw_version=None
):
    if partial and not path.exists():
        return ["pending"] * len(requests)
    page = json.loads(path.read_bytes())
    if raw_version is not None and page.get("rawStatsVersion") != raw_version:
        raise ValueError(f"{path}: stale raw stat fields")
    if (page["source"], page["build"]) != (source, build):
        raise ValueError(f"{path}: stale native page")
    if page.get("probe", "") != probe:
        if partial and probe and "probe" not in page:
            return ["pending"] * len(requests)
        raise ValueError(f"{path}: stale probe profile")
    response = page["result"]
    variants = response["variants"]
    if response["engine"] != ENGINE and not (
        response["engine"] == "" and all(v.get("error") for v in variants)
    ):
        raise ValueError(f"{path}: engine drift")
    statuses = [classify(req, row) for req, row in zip(requests, variants, strict=True)]
    if visit is not None:
        for req, row, status in zip(requests, variants, statuses, strict=True):
            visit(req, row, status)
    return statuses


def reconcile(root, build, rows, partial=False, visitor=None):
    batches = {}
    for row in rows:
        key = row["snapshot"] + "." + row["spec"]
        realms = batches.setdefault(key, {})
        realm = int(row["realm"])
        if realm in realms:
            raise ValueError("duplicate realm")
        realms[realm] = (int(row["eligible_variants"]), int(row["eligible_lots"]))
    results = []
    for key, realms in sorted(batches.items()):
        data = (root / (key + ".input.json")).read_bytes()
        source = sha256(data).hexdigest()
        plan = json.loads(data)
        if plan["characterLevel"] != 90 or key.split(".")[1] != plan["spec"]:
            raise ValueError("actor drift")
        probe = "isolated-main-hand-v1" if plan["spec"] == "frost-death-knight" else ""
        visit = visitor(key, plan) if visitor is not None else None
        requests = plan["variants"]
        if len(set(r["key"] for r in requests)) != len(requests):
            raise ValueError("duplicate native request")
        variants, lots = Counter(), Counter()
        observed = {realm: [0, 0] for realm in realms}
        for start in range(0, len(requests), 64):
            block = requests[start : start + 64]
            path = root / (key + ".pages") / f"{start:05d}.json"
            for req, status in zip(
                block,
                page_status(path, block, source, build, partial, probe, visit),
                strict=True,
            ):
                variants[status] += 1
                seen = set()
                for realm, n in req["lots"]:
                    if realm in seen or realm not in realms or type(n) != int or n < 1:
                        raise ValueError("invalid physical offer counts")
                    seen.add(realm)
                    observed[realm][0] += 1
                    observed[realm][1] += n
                    lots[status] += n
                if not seen:
                    raise ValueError("orphaned request")
        if realms != {realm: tuple(v) for realm, v in observed.items()}:
            raise ValueError(f"{key}: M42 offer counts changed")
        results.append(dict(key=key, source=source, variants=variants, lots=lots))
    return results


def scope_rows(rows, scope):
    if scope not in {"combat", "items", "all"}:
        raise ValueError("unknown metadata scope")
    return [
        row
        for row in rows
        if scope == "all" or (row["spec"] in METADATA_ONLY) == (scope == "items")
    ]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--partial", action="store_true")
    parser.add_argument(
        "--scope",
        choices=("combat", "items", "all"),
        help="M43 combat controls, item-only controls or all 40",
    )
    args = parser.parse_args()
    scope = args.scope or (
        "all"
        if any(
            next(args.root.glob(f"*.{spec}.input.json"), None) for spec in METADATA_ONLY
        )
        else "combat"
    )
    with args.binary.open("rb") as binary:
        build = file_digest(binary, "sha256").hexdigest()
    with COVERAGE.open() as handle:
        results = reconcile(
            args.root, build, scope_rows(csv.DictReader(handle), scope), args.partial
        )
    actors = {"combat": 38, "items": 2, "all": 40}[scope]
    if len(results) != 2 * actors:
        raise ValueError(f"expected both regions for {actors} actors")
    totals = {
        field: sum((r[field] for r in results), Counter())
        for field in ("variants", "lots")
    }
    name = "progress" if args.partial else "complete"
    if scope != "combat":
        name += "-" + scope
    (args.root / (name + ".json")).write_text(
        json.dumps(
            dict(build=build, scope=scope, totals=totals, results=results), indent=2
        )
        + "\n"
    )
    print(json.dumps(totals))


if __name__ == "__main__":
    main()
