"""Verify that the DEV worker keeps unsupported Second Wind comparisons closed."""
import argparse
import json
from pathlib import Path

from verify_dev_gear import FIELDS, require, run
from verify_wind_search import body


def capture(output):
    rows = {}
    for case in ("first", "shared"):
        request = body("mage-fire")
        items = request["profile"]["raid"]["parties"][0]["players"][0]["equipment"]["items"]
        if case == "first":
            items[12], items[13] = {}, {"id": 13968}
            request["slots"] = [12]
        else:
            items[12] = {"id": 11832}
        job = run(request)
        change, = job["bestDps"]["changes"]
        require(job["domainExhausted"] and change["item"] == {"id": 11819}
                and change["oldItem"] == {} and job["native"] == {"unsupported": True},
                "Unverified mana result or inconclusive negative control")
        rows[case] = {k: job[k] for k in FIELDS}
        print(case, job["scored"], job["bestDps"]["gain"], flush=True)
    output.write_text(json.dumps(rows, indent=2)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    capture(parser.parse_args().output)
