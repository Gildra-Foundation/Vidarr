"""Verify rejection of corrupted copies of the saved DEV evidence."""

import argparse
import json
from copy import deepcopy
from pathlib import Path

from gear_acceptance import mob_domain, mob_searches, raid_guard


def verify(d):
    def read(k):
        return json.loads((d / (k + ".json")).read_bytes())

    engine = read("replay-final/wowsims")["engine"]
    native = read("replay-final/native-drops")
    worker = read("dev-smoke")["foreverWorker"]

    def cases(name, check, inputs, mutations):
        if not check(*inputs):
            raise ValueError(f"{name} rejected original evidence")
        passed = []
        for desc, path, replace in mutations:
            values = deepcopy(inputs)
            node = values
            for x in path[:-1]:
                node = node[x]
            node[path[-1]] = replace
            if check(*values) is not False:
                raise ValueError(f"{name} accepted {desc} at {path}")
            passed.append(desc)
        return dict(group=name, passedOriginal=True, rejected=passed)

    rows = [
        cases(
            "creatureControls",
            mob_domain,
            [
                read("forever-mob-reference"),
                read("forever-mob-native"),
                read("native-mobs"),
                engine,
                native["revision"],
                native["catalog"],
            ],
            [
                ("different sample count", [0, "iterations"], 749),
                ("seed", [1, "seed"], 1),
                ("unknown item digest", [2, "items", "6314"], "a" * 64),
                ("inactive bonus leaked", [0, "rows", 0, "disabled"], "b" * 64),
                ("false restoration", [0, "rows", 1, "different"], 0),
                ("edited probe", [1, "rows", 0, "probe"], "c" * 64),
                ("doubled attack power", [1, "rows", 1, "stats", "attackPower"], 20),
                ("different source", [1, "rows", 1, "routes"], []),
                ("wrong activation flag", [1, "rows", 1, "active"], False),
            ],
        ),
        cases(
            "creatureSearches",
            mob_searches,
            [
                read("forever-mob-before"),
                read("forever-mob-dev"),
                read("forever-mob-replay"),
                worker,
                engine,
                native["revision"],
            ],
            [
                ("changed baseline", [0, 0, "baselineDps"], 0),
                ("changed result", [1, 0, "bestDps", "gain"], 0),
                ("old worker", [1, 0, "revision"], "previous"),
                ("wrong target", [1, 0, "native", "targetType"], 3),
                ("inverted flag", [1, 1, "native", "bonusActive"], True),
                ("numeric historical refusal", [0, 1, "native", "unsupported"], 1),
                ("numeric replay refusal", [2, "rows", 2, "presetCheck", "unsupported"], 1),
                ("false hunter support", [1, 2, "native", "unsupported"], False),
                ("altered replay", [2, "rows", 3, "gain"], 1),
                ("wrong label", [1, 1, "rows", 0, "bonus"], "active"),
                ("missing mobile", [1, 3, "rows", 0, "width"], 1440),
                ("other guest sees job", [1, 5, "foreignGuestHTTP"], 200),
            ],
        ),
        cases(
            "raidRoster",
            raid_guard,
            [read("forever-raid-guard"), worker, engine, read("forever-set-dev")[0]],
            [
                ("wrong rejection", [0, "refusals", 1, "reason"], "Invalid profile"),
                ("rejected valid control", [0, "controls", 0, "source"], "combined"),
                ("phantom job", [0, "createdByRefusals"], 1),
                ("false raid drop", [0, "raids", 1, "count"], 1),
                (
                    "reordered case lost",
                    [0, "refusals", 2, "locations"],
                    ["scholomance", "barrow-deeps"],
                ),
            ],
        ),
    ]
    print("PASS", sum(len(r["rejected"]) for r in rows), "tampered inputs rejected")
    (d / "forever-mob-negative-checks.json").write_text(
        json.dumps(rows, indent=2) + "\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path)
    verify(parser.parse_args().reports)
