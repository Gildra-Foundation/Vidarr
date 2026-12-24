"""Probe high haste and secondary DR in the combined Slayer build."""

from concurrent.futures import ThreadPoolExecutor
import csv
import sys
from frenzy_reference import measure

if __name__ == "__main__":
    with ThreadPoolExecutor(2) as pool:
        rows = list(
            pool.map(
                lambda rating: measure((7, 120, rating), True), [1200, 1353, 1600, 1937]
            )
        )
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
