"""SimC native Sentinel APL with and without Critical Precision."""

from concurrent.futures import ThreadPoolExecutor
import csv
import sys
import marks_batch as m

RAPID = "--rapid" in sys.argv
TS = "--trueshot" in sys.argv
LOCK = "--lock" in sys.argv or TS
EXTRA = "--extra" in sys.argv or LOCK
BUILDS = (
    m.TRUESHOT
    if TS
    else (
        (m.LOCK.keys() - m.TRUESHOT.keys())
        if LOCK
        else m.EXTRA if EXTRA else m.RAPID if RAPID else m.SENTINEL
    )
)


def case(i):
    build = list(BUILDS)[i // len(m.RATINGS)]
    return (
        build,
        *m.sample(
            sys.argv[1],
            287,
            m.RATINGS[i % len(m.RATINGS)],
            (
                101000000
                if TS
                else (
                    97000000
                    if LOCK
                    else 87000000 if EXTRA else 80000000 if RAPID else 74000000
                )
            )
            + i,
            5000,
            build=build,
        ),
    )


if __name__ == "__main__":
    w = csv.writer(sys.stdout, lineterminator="\n")
    w.writerow(
        "build ilevel agility weapon_sum crit haste mastery versatility seed n auto arcane steady aimed".split()
        + (["rapid", "unload"] if EXTRA else ["rapid"] if RAPID else [])
        + ["dps", "se"]
    )
    with ThreadPoolExecutor(4) as pool:
        w.writerows(pool.map(case, range(len(BUILDS) * len(m.RATINGS))))
