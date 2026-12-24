"""Positive purchase control using a deliberately undergeared first ring."""

from pathlib import Path
import json
import sys
import tempfile

from .ring_lots import ROOT, run

WEAK = "finger1=charged_sandstone_band,id=158366,bonus_id=13750"


def control(binary, stock):
    if stock.name != "MID2_Warrior_Fury.simc":
        raise ValueError("Expected MID2 Fury")
    lines = stock.read_text().splitlines()
    (index,) = [i for i, line in enumerate(lines) if line.startswith("finger1=")]
    lines[index] = WEAK
    market = json.loads((ROOT / "ring_lots.json").read_bytes())
    market["budgetCopper"] = 50000
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / stock.name
        path.write_text("\n".join(lines) + "\n")
        result = run(binary, path, 72, market, 500, 420000000)
    return dict(control=WEAK, market=market, report=result)


if __name__ == "__main__":
    print(
        json.dumps(
            control(Path(sys.argv[1]), Path(sys.argv[2])), indent=2, allow_nan=False
        )
    )
