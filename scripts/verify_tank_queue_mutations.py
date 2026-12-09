"""Reject partial runs, lost attempts and unsafe recommendations in real queue traces."""
import argparse
from copy import deepcopy
from gear_tank_queue import GROUPS, audit, read
from pathlib import Path


def verify(doc, group, folder):
    audit(doc, group, folder)
    def reject(label, change):
        data = deepcopy(doc)
        change(data)
        if data == doc:
            raise ValueError(f"No change for {label}")
        try:
            audit(data, group, folder)
        except ValueError:
            print("REJECT", group, label)
            return
        raise ValueError(f"Undetected change in {label}")

    def row(d):
        return d["rows"][0]

    def first(d):
        return next(r for r in row(d)["targets"] if r["eligible"])

    reject("worker overload", lambda d: d.update(peak=4))
    reject("wrong roster", lambda d: d["rows"].reverse())
    reject("timeout", lambda d: row(d).update(end=row(d)["start"]+600000))
    reject("partial data", lambda d: row(d)["coverage"].update(lootItemsChecked=339))
    reject("missing measurement", lambda d: row(d)["fights"].pop())
    reject("unsuccessful request", lambda d: row(d)["fights"][0].__setitem__(2, 503))
    reject("lost progress", lambda d: row(d)["progress"].pop())
    reject("missing seed", lambda d: row(d)["attempts"][2].pop("seed"))
    reject("duplicated seed", lambda d: row(d)["attempts"][3].update(seed=row(d)["attempts"][2]["seed"]))
    reject("wrong item", lambda d: row(d)["attempts"][7].update(item=0))
    reject("missing magic", lambda d: first(d)["tank"].pop(1))
    reject("changed samples", lambda d: first(d)["tank"][2]["after"].update(samples=749))
    reject("incorrect engine", lambda d: first(d)["tank"][0].update(engine="other"))
    reject("wrong confidence", lambda d: first(d)["comparisons"][0].update(margin=-1))
    reject("incorrect recommendation", lambda d: first(d).update(eligible=False))
    reject("missing replacement", lambda d: row(d)["targets"].remove(first(d)))
    reject("wrong gain", lambda d: first(d).update(percent=-1))
    reject("unsafe replacement", lambda d: first(d)["tank"][0]["after"].update(deaths=1))
    if group == "four":
        reject("queue bypass", lambda d: d["rows"][2].update(start=d["rows"][2]["created"]))
        reject("wrong position", lambda d: d["rows"][3].update(position=1))
        reject("previous overload", lambda d: d["rows"][1]["status"].update(fights_503=7))
    return audit(doc, group, folder)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("reference", type=Path)
    parser.add_argument("groups", nargs="+", choices=GROUPS)
    args = parser.parse_args()
    for group in args.groups:
        verify(read(args.folder/(group+".json")), group, args.reference)
