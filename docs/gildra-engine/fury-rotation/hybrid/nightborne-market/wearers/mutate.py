"""Rebuild one isolated Rust market edit per case. Reuse the audited harness."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "view-boundary"))
from mutations import BIT, run


def edits(width):
    yield "mask_alias", "intake", BIT, f"1u64 << wearer.index().min({width - 2})"
    yield "previous_stride", "catalog", "self.index() % RACES.len()", f"self.index() % {width//2 - 1}"
    if width == 40:
        yield "shift_id", "catalog", "return records[i].1;", "return records[i].1 % 32 + 1;"
        yield "second_level", "catalog", "Self::$second => $b", "Self::$second => $a"
        yield "second_order", "catalog", "$(Self::$second,)+", "$(Self::$first,)+"
        yield "fallback", "catalog", "records[i].0.eq_ignore_ascii_case(name)", "i == 0"
        return
    cases = {
        42: [("nightborne", "Nightborne", 27, 1)],
        46: [
            ("haranir_horde", "HaranirHorde", 20, 1),
            ("haranir_alliance", "HaranirAlliance", 21, 2),
        ],
        50: [
            ("earthen_horde", "EarthenHorde", 18, 1),
            ("earthen_alliance", "EarthenAlliance", 19, 2),
        ],
    }
    for name, variant, race, side in cases[width]:
        yield f"{name}_faction", "catalog", f'("{name}", {side},', f'("{name}", {3-side},'
        yield f"{name}_level", "catalog", f"{variant}90: 90", f"{variant}90: 81"
        for label, other in [("previous", race - 1), ("next", race + 1)]:
            yield (
                f"{name}_{label}",
                "catalog",
                "check(race.into(), side.into(), wearer)",
                f"check(if race == {race} {{ {other}. }} else {{ race.into() }}, side.into(), wearer)",
            )


if __name__ == "__main__":
    run(list(edits(int(sys.argv[1]))))
