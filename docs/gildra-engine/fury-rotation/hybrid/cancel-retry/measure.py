"""Collect paired estimates and CPU/RSS without parsing gameplay observations."""

import json
from pathlib import Path
import sys
from measure_hybrid_scaling import measure

exe, output = (Path(arg).resolve() for arg in sys.argv[1:3])
workers = int(sys.argv[3])
raw, timing = measure([str(exe), str(workers)])
with output.with_suffix(".csv").open("xb") as stream:
    stream.write(raw)
with output.with_suffix(".json").open("x") as stream:
    print(json.dumps({**timing, "workers": workers}), file=stream)
