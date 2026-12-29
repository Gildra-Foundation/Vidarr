"""One process for all four timing rules. No archive or score inputs."""

import hashlib
import json
from pathlib import Path
import sys
from measure_hybrid_scaling import measure

exe, out = (Path(arg).resolve() for arg in sys.argv[1:])
forecast = out / "forecast.csv"
if forecast.exists():
    raise FileExistsError(forecast)
raw, timing = measure([str(exe), "2"])
with forecast.open("xb") as stream:
    stream.write(raw)
with (out / "forecast.sha256").open("x") as stream:
    stream.write(f"{hashlib.sha256(raw).hexdigest()}  forecast.csv\n")
with (out / "time.json").open("x") as stream:
    print(json.dumps(timing), file=stream)
