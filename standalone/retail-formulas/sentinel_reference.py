"""SimC native Sentinel APL with and without Critical Precision."""

from concurrent.futures import ThreadPoolExecutor
import csv
import sys
import marks_batch as m


def case(i):
    build = list(m.SENTINEL)[i // len(m.RATINGS)]
    return (
        build,
        *m.sample(
            sys.argv[1],
            287,
            m.RATINGS[i % len(m.RATINGS)],
            74000000 + i,
            5000,
            build=build,
        ),
    )


if __name__ == "__main__":
    w = csv.writer(sys.stdout, lineterminator="\n")
    w.writerow(
        "build ilevel agility weapon_sum crit haste mastery versatility seed n auto arcane steady aimed dps se".split()
    )
    with ThreadPoolExecutor(4) as pool:
        w.writerows(pool.map(case, range(len(m.SENTINEL) * len(m.RATINGS))))
