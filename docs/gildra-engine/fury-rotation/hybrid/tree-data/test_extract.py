"""One-off verification at extraction time, with the original DB2 rows."""

import copy
import json
import sys
from extract import rules, EDGE, NODE

original = list(map(json.loads, sys.stdin))
data = rules(original)
print(
    "nodes",
    len(data),
    "edges",
    sum(len(r[5]) for r in data),
    "granted",
    sum(r[2] for r in data),
)
print("gates", sorted(set(r[3] for r in data)))
print("cross", [(r[0], r[4]) for r in data if r[4]])
print("caps", [(r[0], r[6]) for r in data if r[6]])
edge = next(i for i, row in enumerate(original) if i and row[0] == EDGE)
node = next(i for i, row in enumerate(original) if i and row[0] == NODE)
for name, edit in [
    ("build", lambda r, n: r[0].update(build="12.1.5")),
    ("edge_type", lambda r, n: r[edge].__setitem__(3, "3")),
    ("edge_target", lambda r, n: r[edge].__setitem__(2, "0")),
    ("first_rank", lambda r, n: r[node].__setitem__(2, "16")),
    ("incomplete", lambda r, n: r.pop()),
    ("free", lambda r, n: n[94803].update(freeNode=False)),
    ("parents", lambda r, n: n[90326]["prev"].clear()),
    ("tier", lambda r, n: n[110412]["entries"].reverse()),
    ("apex", lambda r, n: n[110412]["rankLevels"][0].update(maxRanks=4)),
    ("gate", lambda r, n: n[110412].update(reqPoints=12)),
    ("thunder", lambda r, n: n[94785].update(requiresNode=0)),
    ("visibility", lambda r, n: n[90325].update(visibleFor=[71])),
]:
    rows = copy.deepcopy(original)
    edit(rows, {n["id"]: n for n in rows[0]["nodes"]})
    try:
        rules(rows)
    except ValueError as error:
        print(name, "rejected", error)
    else:
        raise AssertionError(name)
