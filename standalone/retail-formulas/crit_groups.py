"""Compare two prespecified grouping policies on the same saved screens."""

import argparse
import mixed_search as x
from paired_iterations import ByHasteCrit

BUILDS = (
    "both_procs",
    "mid2_class",
    "hero_seven",
    "stargazer",
    "moons_blessing",
    "lunar_storm",
    "radiant_edge",
    "omnium",
)


def compare(build, method, sim):
    screen = x.load_screen(build, method)
    first = x.seed(build, method) + len(screen["grid"])
    previous = x.check_final(screen, build, first, x.path(build, method, "final"))
    current = x.check_final(
        screen,
        build,
        first,
        x.path(build, method, "crit_groups"),
        sim,
        ByHasteCrit,
    )
    for name, result in (("haste", previous), ("haste+crit", current)):
        f = result["final"]
        print(
            build,
            method,
            name,
            f["remaining"],
            f["fights"],
            result["discarded"],
            round(f["seconds"], 3),
            round(result["total_seconds"], 3),
            flush=True,
        )
    return current


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("sim", nargs="?")
    parser.add_argument("--build", choices=BUILDS)
    args = parser.parse_args()
    for build in ([args.build] if args.build else BUILDS):
        ref, model = (compare(build, m, args.sim) for m in ("reference", "model"))
        print(build, ref["total_seconds"] / model["total_seconds"], flush=True)
