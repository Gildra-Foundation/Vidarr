"""One DEV request differing from the belt control only by its explicit tank assignment."""
import argparse
import json
from pathlib import Path
from verify_dev_gear import FIELDS, check, require, run
from verify_reactive_search import body


def verify():
    request = body("belt")
    request["profile"]["raid"]["tanks"] = [dict(type="Player",index=0)]
    job = run(request)
    winner = job["bestDps"]
    check(winner,job)
    change, = winner["changes"]
    require(job["native"]=={"unsupported":True} and change["item"]=={"id":276742}
            and change["oldItem"]=={} and job["domainExhausted"] and job["scored"]==2,
            "Unexpected incoming hit result")
    return {k:job[k] for k in FIELDS}


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report",type=Path)
    args = parser.parse_args()
    args.report.write_text(json.dumps(verify(),indent=2)+"\n")
    print("PASS")
