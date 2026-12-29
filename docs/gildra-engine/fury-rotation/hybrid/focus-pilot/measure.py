"""Compare old and new Rust cores on the same overlapping lists."""

import csv
from hashlib import sha256
from pathlib import Path
import sys
from measure_hybrid_scaling import measure


def record(first, current, out):
    out.mkdir()
    with (out / "time.csv").open("x") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow("trial mode workers wall_s user_s sys_s rss_kib digest".split())
        for trial in range(3):
            for workers in ((1, 3) if trial != 1 else (3, 1)):
                modes = ["all", "prior", "both"]
                if workers == 3:
                    modes.reverse()
                for mode in modes[trial:] + modes[:trial]:
                    binary = first if mode == "prior" else current
                    action = "all" if mode == "all" else "focus"
                    raw, usage = measure([binary, action, str(workers)])
                    rows = out / f"{mode}.txt"
                    if rows.exists():
                        if rows.read_bytes() != raw:
                            raise ValueError(f"{mode}/{workers}")
                    else:
                        rows.write_bytes(raw)
                    writer.writerow(
                        [trial, mode, workers, *usage.values(), sha256(raw).hexdigest()]
                    )
                    stream.flush()


if __name__ == "__main__":
    record(*(Path(p).resolve() for p in sys.argv[1:]))
