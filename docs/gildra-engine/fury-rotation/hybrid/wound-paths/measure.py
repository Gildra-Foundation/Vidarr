"""Compare a release forecast against the optional tick ledger."""

from pathlib import Path
import csv
import sys
from measure_hybrid_scaling import measure

plain, audit, out = map(lambda p: Path(p).resolve(), sys.argv[1:])
out.mkdir()
with (out / "time.csv").open("x") as stream:
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow("seed groups workers mode wall_s user_s sys_s rss_kib".split())
    for seed, groups in [(809657, 256), (7001251, 1024)]:
        expected = None
        for exe, workers in ((plain, 2), (audit, 2), (audit, 1)):
            mode = "audit" if exe == audit else "plain"
            args = [str(exe), str(workers), str(seed), str(groups)]
            if exe == audit:
                args.append(str(out / f"cells-{seed}-{workers}.csv"))
            forecast, timing = measure(args)
            writer.writerow([seed, groups, workers, mode, *timing.values()])
            stream.flush()
            if expected is None:
                expected = forecast
                (out / f"forecast-{seed}.csv").write_bytes(forecast)
            elif expected != forecast:
                raise ValueError(f"forecast differs at {seed} {workers}")
        data = (out / f"cells-{seed}-2.csv").read_bytes()
        if data != (out / f"cells-{seed}-1.csv").read_bytes():
            raise ValueError(f"ticks differ at {seed}")
        (out / f"cells-{seed}-2.csv").rename(out / f"cells-{seed}.csv")
        (out / f"cells-{seed}-1.csv").unlink()
