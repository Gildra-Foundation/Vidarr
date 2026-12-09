"""Capture the six complete glove pools on DEV."""
import argparse
from pathlib import Path

from verify_ironweave_search import capture
from verify_swine_search import SPECS, body

CASES = {s:(s,6,"razorfen-downs",3) for s in SPECS}
ITEMS = dict.fromkeys(SPECS,10760)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    capture(parser.parse_args().folder,CASES,body)
