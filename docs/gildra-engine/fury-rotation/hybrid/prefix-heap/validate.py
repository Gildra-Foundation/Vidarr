"""Corrupt one part of a saved report at a time. Never call the solver here."""

from check import HASHES, INPUT, KEYS, MAX_HEAP, VALUES, read, verify


def main():
    rows = read(INPUT)
    _, reference = verify(rows)
    total = 0

    def reject(changed):
        nonlocal total
        try:
            verify(changed, reference)
        except ValueError:
            total += 1
        else:
            raise AssertionError("corruption accepted")

    reject(rows[:-1])
    reject(rows + [rows[0]])
    reject([rows[0], *rows[:-1]])
    for field in HASHES:
        # Even a consistent replacement across all streams must fail on replay.
        reject([{**r, field: "f" * 64} for r in rows])
    tested = set()
    for i, r in enumerate(rows):
        case = (r["inputs"], r["shape"], r["method"], r["workers"])
        if case in tested:
            continue
        tested.add(case)
        edits = [(k, "unknown") for k in KEYS]
        edits += [(k, str(int(r[k]) + 1)) for k in VALUES[:11]]
        edits += [(k, "0") for k in VALUES[11:]]
        edits += [(k, "0" * 64) for k in HASHES]
        for live, peak in [("pilot_live", "pilot_peak"), ("live_bytes", "peak_bytes")]:
            edits += [(live, str(int(r[peak]) + 1)), (peak, str(MAX_HEAP + 1))]
        for k, value in edits:
            reject([*rows[:i], {**r, k: value}, *rows[i + 1 :]])
    print("configurations", len(tested), "rejected", total)


if __name__ == "__main__":
    main()
