"""Exercise the fixed-target dispel and retaliation controls for one preset."""
import argparse
from pathlib import Path
from native_dispels import EFFECTS, project
from verify_stationary import run

if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","reference","probe","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--spec",required=True)
    args = vars(parser.parse_args())
    spec = args.pop("spec")
    run(**args,specs=[spec],effects=EFFECTS,convert=project)
