"""One retry of the three unmodified exports with a 160 MiB budget."""

import sys
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
tools = runpy.run_path(str(HERE.parent / "party-reuse/compare.py"))

if __name__ == "__main__":
    print(tools["r"].encode(tools["measure"](Path(sys.argv[1]).resolve(), 160)))
