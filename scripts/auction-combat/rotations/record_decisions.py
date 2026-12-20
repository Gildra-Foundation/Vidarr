"""Private Forever control with a second JSON line containing paired samples.

Run with the same arguments as forever_control.py and --once cold. Redirect
stdout to a private file. Never commit that file or pass it to other users.
"""
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import forever_control
import gear_core


def main():
    capture=[]
    decide=gear_core.decide

    def record(baseline,samples,base,cost,gear,current,efficient):
        result=decide(baseline,samples,base,cost,gear,current,efficient)
        capture.append([list(baseline),list(samples),base,cost,gear,current,efficient,result])
        return result

    gear_core.decide=record
    try:
        forever_control.main()
        print(json.dumps(capture,allow_nan=False))
    finally:
        gear_core.decide=decide


if __name__=="__main__":
    main()
