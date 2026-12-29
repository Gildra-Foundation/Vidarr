"""Enumerate outcome probabilities in integers and check altered copies of the probe."""

from itertools import product
from math import isclose
from pathlib import Path
import runpy
import tempfile

TARGETS = {1, 4, 15}
CHANGES = {
    "miss_after_crit": ("min(chance, 1.0 - miss)", "min(chance, 1.0)"),
    "independent_white_roll": ("min(chance, 1.0 - miss)", "chance * (1.0 - miss)"),
    "crit_chance": ("min(chance, 1.0 - miss)", "min(chance + 0.01, 1.0 - miss)"),
    "crit_bonus_only": ("(2.0 * crit - 1.0)", "crit"),
    "dwarf": ("(2.0 * crit - 1.0)", "(2.0 * 1.02 - 1.0)"),
    "wrong_order": ("(2.0 * crit - 1.0) * bonus", "((1.0 + bonus) * crit - 1.0)"),
    "offset": ("target - 1", "target"),
    "all_targets": ("mask & (1 << (target - 1))", "True"),
    "experience": ("factor = versus", "factor = 1.10"),
    "wrong_mask": ("mask=16393", "mask=9"),
    "unsupported_target": ("<= target <= 15", "<= target <= 16"),
}


def verify(expected):
    for target in [0, 16, 20, 21, 86, 91]:
        try:
            expected(target, 0)
        except ValueError:
            continue
        raise AssertionError(f"target={target}")
    n = 0
    for target, chance, miss, bonus in product(
        range(1, 16), range(111), (0, 19), (100, 105, 110, 120)
    ):
        # Counts out of 100 equiprobable cells. The first 19 (or 0) are reserved for misses.
        hit_count = max(0, 100 - miss - chance)
        crit_count = 100 - miss - hit_count
        # The value of each critical hit is midway between two matched-strength
        # controls, Pandaren and Dwarf. Use integer 1/10000 hit units.
        ordinary = 10000 + 100 * bonus
        dwarf = 10000 + 104 * bonus
        damage = 10000 * hit_count + (ordinary + dwarf) // 2 * crit_count
        value = damage * (101 if target in TARGETS else 100) / 100000000
        got = expected(target, chance / 100, bonus / 100, miss / 100)
        if not isclose(got, value, rel_tol=1e-14):
            raise AssertionError(
                f"target={target} p={chance} miss={miss} bonus={bonus} got={got:.8f} wanted={value:.8f}"
            )
        n += 1
    return n


def main():
    source = Path(__file__).with_name("probe.py").read_text()
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "probe.py"
        for name in ["baseline", *CHANGES, "restored"]:
            candidate = source
            if name in CHANGES:
                old, new = CHANGES[name]
                if source.count(old) != 1:
                    raise ValueError(name)
                candidate = source.replace(old, new)
            path.write_text(candidate)
            model = runpy.run_path(str(path))
            try:
                n = verify(model["expected"])
            except AssertionError as err:
                if name not in CHANGES:
                    raise
                print(name, "killed", err)
            else:
                if name in CHANGES:
                    raise AssertionError(name)
                print(name, "ok", n)


if __name__ == "__main__":
    main()
