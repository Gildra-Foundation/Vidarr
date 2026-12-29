"""Run checks after controlled edits to the archived numerical evidence."""

from copy import deepcopy
import json
from verify import HERE, contrast, receipts, read_market, c

base, _ = read_market()
inputs, trial = [
    json.loads(line) for line in (HERE / "results/rows.jsonl").read_text().splitlines()
]
source = json.loads((HERE / "equipped.jsonl").read_text().splitlines()[0])["actor"]


def check(rows, gear):
    status = contrast(rows, 3.2, 104)
    c.require(status is trial["unresolved"], "threshold")
    receipts(inputs["gear"][0], gear, base["actor"])


def test(label, edit):
    rows, gear = deepcopy((trial["rows"], source))
    edit(rows, gear)
    try:
        check(rows, gear)
    except ValueError:
        print(label, "rejected")
    else:
        raise ValueError(f"{label} accepted")


check(deepcopy(trial["rows"]), source)
print("baseline verified")
test("leader", lambda rows, _: rows[1].update(leader=106))
test("sign", lambda rows, _: rows[1].update(delta_dps=-rows[1]["delta_dps"]))
test("error", lambda rows, _: rows[1].update(se_dps=rows[1]["se_dps"] * 1.01))
test("relative_gain", lambda rows, _: rows[1].update(vs_93_pp=-1.0))
test("relative_error", lambda rows, _: rows[1].update(se_pp=rows[1]["se_pp"] * 1.01))
test("sum", lambda _, gear: gear["equipped_stats"][0].__setitem__(3, 1))
test(
    "contribution",
    lambda _, gear: gear["owned_variants"][0]["plain"]["stats"].__setitem__(0, 100),
)
test(
    "lot",
    lambda _, gear: next(v for v in gear["owned_variants"] if v["slot"] == "head")[
        "key"
    ].update(lot=1291828066),
)
check(deepcopy(trial["rows"]), source)
print("restored verified")
