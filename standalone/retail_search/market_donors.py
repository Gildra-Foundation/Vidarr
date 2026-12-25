"""One raw stat probe per distinct bare gear change plus per-profile controls."""

import argparse
import json
from pathlib import Path
from .hybrid_stats import actors


def identity(request):
    # Include the exact slot and ordered native inputs. Prices and stock never
    # affect raw stats. Avoid relying on the abbreviated auction key alone.
    return json.dumps(
        {k: v for k, v in request.items() if k != "lots"},
        sort_keys=True,
        separators=(",", ":"),
    )


def plans(source, controls, weapons=False):
    seen = set()
    for region in ("eu-20261225-0622", "us-20261225-0018"):
        for _, slug, *_ in actors():
            name = region + "." + slug
            path = name + ".input.json"
            original = json.loads((source / path).read_bytes())
            if original["spec"] != slug or original["characterLevel"] != 90:
                raise ValueError("unexpected source actor")
            control = json.loads((controls / path).read_bytes())["variants"][0]
            rows = original["variants"]
            if control not in rows or len({r["key"] for r in rows}) != len(rows):
                raise ValueError("control drift or duplicate variant")
            selected = [control]
            for r in rows:
                if weapons and r["itemClassId"] != 2:
                    continue
                key = identity(r)
                if key not in seen:
                    seen.add(key)
                    if r != control:
                        selected.append(r)
            yield name, json.dumps(
                {**original, "variants": selected}, separators=(",", ":")
            ).encode()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("source", type=Path)
    p.add_argument("controls", type=Path)
    p.add_argument("target", type=Path)
    p.add_argument("--weapons", action="store_true")
    args = p.parse_args()
    args.target.mkdir()
    total = 0
    for name, raw in plans(args.source, args.controls, args.weapons):
        (args.target / (name + ".input.json")).write_bytes(raw)
        total += len(json.loads(raw)["variants"])
    print(total)


def load_raw(
    root, source, controls, build, partial, visit, weapons=False, coverage=None
):
    """Only import model inputs. No actor's applied vector enters the shared cache."""
    from hashlib import sha256
    from .market_metadata import page_status

    cache = {}
    for name, raw in plans(source, controls, weapons):
        if (root / (name + ".input.json")).read_bytes() != raw:
            raise ValueError("donor plan changed")
        digest = sha256(raw).hexdigest()
        plan = json.loads(raw)
        probe = "isolated-main-hand-v1" if plan["spec"] == "frost-death-knight" else ""
        rows = plan["variants"]

        def record(req, row, status):
            if status != "native_resolved":
                return
            key = identity(req)
            inputs = visit(name, req, row)
            if cache.setdefault(key, inputs) != inputs:
                raise ValueError("conflicting raw input on control")

        for i in range(0, len(rows), 64):
            statuses = page_status(
                root / (name + ".pages") / f"{i:05d}.json",
                rows[i : i + 64],
                digest,
                build,
                partial,
                probe,
                record,
                raw_version=2,
            )
            if coverage is not None:
                coverage.update(statuses)
    return cache
