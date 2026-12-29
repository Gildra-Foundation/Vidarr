"""Paired cold processes. Reuse the original manifests and collectors for all inputs."""

from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
sys.path[:0] = [str(BASE / p) for p in ("precision-holdout", "identity-replay")]
import run as holdout
import collect

r = collect.r
measure = r.measure
F = 8192


def record(exe, folder):
    folder.mkdir()
    r.GROUPS = 512
    for i in range(3):
        for model in (["fixed", "enrage"] if i % 2 == 0 else ["enrage", "fixed"]):
            extra = ["--priority", model]

            def ask(args):
                return measure([*args[:-1], *extra, args[-1]])

            def batch(args):
                return ask([*args[:-1], "--final-groups", str(F), args[-1]])

            holdout.measure = ask
            r.measure = batch
            place = folder / f"{model}-{i}"
            place.mkdir()
            holdout.records(exe, place / "holdout", F)
            r.record(
                exe,
                place / "actors",
                profiles=collect.PROFILES,
                seeds={"plate": 12039141},
                series=lambda: [("plate", [11], 3)],
                memory_mib=192,
            )


if __name__ == "__main__":
    record(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
