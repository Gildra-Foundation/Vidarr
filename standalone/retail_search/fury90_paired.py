"""M86. Fresh matched-seed native controls for the distinct M82 winners."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace

from .fury90_gems import pool, quote
from .fury90_gems_probe import probe, verify
from .fury90_results import code, offers
from .fury90_screen import changes, check_gear, confirm, profile
from .fury_build import Native

# Freeze selection before measuring. The first entry in each group won the
# 6,000-fight control, the second the hybrid, and the third a 2,000-fight audit.
LEADERS = {
    "eu": ("cc88fad240c08971", "3314951602ac6af4", "e575e10f646b4778"),
    "us": ("88f05129e6feda77", "53f433f64d980fcb", "3b8aeb8ba460fcba"),
}
ACTOR_SHA256 = "91a8cbd8f2285d30db829f80ee6e58752ba034c66f5b3d5f866be09f3f9ad11e"
N = 500
SEEDS = tuple(
    int(sha256(f"fury90-m86-{i}".encode()).hexdigest()[:7], 16) for i in range(24)
)


def receipts(root):
    """Deduplicate the same regional purchases across worlds, never their prices."""
    jobs, prices = {}, {}
    for (snapshot, _), group in offers(root / "m82/reference/offers.jsonl").items():
        selected = {}
        for commands, row in group.items():
            name = code(commands)
            if name not in LEADERS[snapshot[:2]]:
                continue
            catalog = pool(root, snapshot)
            choice = quote([catalog[tuple(v)] for v in row["enhancements"]])
            previous, _ = jobs.setdefault(name, (commands, choice))
            if (
                row["parts"]
                or row["cost"]
                or row["total"] != choice.cost
                or tuple(sorted(choice.commands)) != commands
                or name in selected
                or previous != commands
            ):
                raise ValueError("unmatched M82 purchase")
            selected[name] = choice.cost
        if not selected or prices.setdefault(snapshot, selected) != selected:
            raise ValueError("inconsistent regional purchases")
    if set(jobs) != set().union(*LEADERS.values()):
        raise ValueError("missing M82 leader")
    return jobs, prices


def preflight(root, out, jobs):
    binary = Native.ENCHANTS.executable(root)
    Native.ENCHANTS.verify(binary)
    actor = profile()
    if sha256(("\n".join(actor[0]) + "\n").encode()).hexdigest() != ACTOR_SHA256:
        raise ValueError("unexpected Slayer profile")
    base = json.loads((root / "m82/gems/gear.json").read_bytes())
    # These are retained hosts. All 46 fields and identity on every slot must
    # reproduce the verified no-upgrade inventory plus only the purchased stats.
    page = [SimpleNamespace(commands=cmd) for cmd, _ in jobs.values()]
    levels = {(): []}
    for (cmd, choice), gear in zip(
        jobs.values(), probe(binary, out, actor, page), strict=True
    ):
        verify(base, gear, choice)
        levels[cmd] = check_gear(gear, changes(cmd, actor[1]), base)
    return levels


def run(root, out, workers):
    if workers not in (1, 2):
        raise ValueError("expected one or two workers")
    start = perf_counter()
    out.mkdir(parents=True, exist_ok=False)
    jobs, _ = receipts(root)
    levels = preflight(root, out, jobs)
    ready = perf_counter()
    elapsed = {}
    for i, seed in enumerate(SEEDS, 1):
        before = perf_counter()
        batch = confirm(root, out / str(seed), levels, N, seed, workers)
        if {k: v["levels"] for k, v in batch.items()} != levels:
            raise ValueError("gear changed in combat")
        elapsed[seed] = perf_counter() - before
        print(i, seed, round(elapsed[seed], 3), flush=True)
    timing = dict(
        workers=workers,
        setup=ready - start,
        batches=elapsed,
        wall=perf_counter() - start,
    )
    (out / "timing.json").write_text(json.dumps(timing) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "out"):
        p.add_argument(name, type=lambda s: Path(s).resolve())
    p.add_argument("--workers", type=int, default=2)
    run(**vars(p.parse_args()))
