"""SimC native Sentinel APL with and without Critical Precision."""

from concurrent.futures import ThreadPoolExecutor
import csv
import sys
import marks_batch as m

BUILDS, SEED = m.controls(sys.argv)
RAPID = all(b in m.CHANNELS for b in BUILDS)
EXTRA = all(b in m.EXTRA or b in m.LOCK for b in BUILDS)


def case(i):
    build = list(BUILDS)[i // len(m.RATINGS)]
    return (
        build,
        *m.sample(
            sys.argv[1],
            287,
            m.RATINGS[i % len(m.RATINGS)],
            SEED + i,
            (
                20000
                if build in m.FIRE
                or build in m.QUIVER
                or build in m.AIM
                or build in m.WITH_EXPLOSIVE
                else 5000
            ),
            build=build,
        ),
    )


if __name__ == "__main__":
    w = csv.writer(sys.stdout, lineterminator="\n")
    w.writerow(
        "build ilevel agility weapon_sum crit haste mastery versatility seed n auto arcane steady aimed".split()
        + (["rapid", "unload"] if EXTRA else ["rapid"] if RAPID else [])
        + (["explosive"] if all(b in m.WITH_EXPLOSIVE for b in BUILDS) else [])
        + (["kill", "kill_unload"] if all(b in m.EXECUTE for b in BUILDS) else [])
        + (["volley"] if all(b in m.WITH_VOLLEY for b in BUILDS) else [])
        + (["bleed", "bleed_dps"] if all(b in m.FINISH for b in BUILDS) else [])
        + ["dps", "se"]
    )
    with ThreadPoolExecutor(4) as pool:
        w.writerows(pool.map(case, range(len(BUILDS) * len(m.RATINGS))))
