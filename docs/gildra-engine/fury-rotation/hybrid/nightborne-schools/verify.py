"""Check the model against per-school maxima and exercise changed Python copies."""

from itertools import product
from math import isclose
from pathlib import Path
import runpy
import tempfile

ROOT = Path(__file__).resolve().parent
MUTANTS = (
    ("physical_bonus", "1.01 * nature", "1.01 * physical"),
    ("no_bonus", "1.01 * nature", "nature"),
    ("double_bonus", "1.01 * nature", "1.0201 * nature"),
    ("sum_schools", "after = max(", "after = (lambda a,b:a+b)("),
    (
        "only_pure",
        "1.01 * nature if mask & 126",
        "1.01 * nature if mask & 126 and mask != 9",
    ),
    ("nature_only", "1.01 * nature if mask & 126", "1.01 * nature if mask & 8"),
)


def check(multiplier):
    count = 0
    for mask, p, m in product(range(1, 128), (0.85, 1.0, 1.005, 1.2), (0.7, 1.0, 1.2)):
        physical = [p] if mask & 1 else []
        magic = [m for bit in range(1, 7) if mask & (1 << bit)]
        expected = max(physical + [x * 101 / 100 for x in magic]) / max(
            physical + magic
        )
        if not isclose(multiplier(mask, p, m), expected, rel_tol=1e-14):
            raise ValueError(f"{mask} {p} {m}")
        count += 1
    return count


def main():
    source = (ROOT / "audit.py").read_text()
    with tempfile.TemporaryDirectory() as work:
        script = Path(work) / "audit.py"
        for name, old, new in [
            ("baseline", None, None),
            *MUTANTS,
            ("restored", None, None),
        ]:
            if old and source.count(old) != 1:
                raise ValueError(name)
            changed = source.replace(old, new) if old else source
            script.write_text(changed)
            model = runpy.run_path(str(script))
            try:
                n = check(model["multiplier"])
            except ValueError as exc:
                if not old:
                    raise
                print(name, "killed", exc)
            else:
                if old:
                    raise AssertionError(name)
                print(name, "ok", n)


if __name__ == "__main__":
    main()
