"""Recheck the original 16 profiles with the same seeds and optional final pass."""

from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "identity-replay"))
import collect

r = collect.r
MEASURE = r.measure
F = 8192


def record(exe, out):
    r.GROUPS = 512
    out.mkdir()

    def extended(command):
        return MEASURE([*command[:-1], "--final-groups", str(F), command[-1]])

    for i, seed in enumerate((12039141, 12039142, 12039143)):
        for mode in (
            ["default", "extended"] if i % 2 == 0 else ["extended", "default"]
        ):
            r.measure = extended if mode == "extended" else MEASURE
            r.record(
                exe,
                out / f"{mode}-{i}",
                profiles=collect.PROFILES,
                seeds={"plate": seed},
                series=lambda: [("plate", [11], 3)],
                memory_mib=192,
            )


if __name__ == "__main__":
    record(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
