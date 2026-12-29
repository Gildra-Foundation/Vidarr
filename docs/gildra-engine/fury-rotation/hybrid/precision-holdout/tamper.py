"""Exercise numerical checks after bypassing container-level hashes in memory."""

from copy import deepcopy
from audit import HERE, INPUT, REPLAY, audit, select, compare, read, c, gzip, json

root = HERE / "runs"
original = list(audit(root))
cost = c.table(root / "time.csv")
case = next(select())
(profile,) = [
    v for v in c.table(INPUT / "cases.csv") if v["profile"] == case["profile"]
]
c.SNAPSHOT, c.REALM, c.BUDGET = case["job"].split("/")
pilot = json.loads(gzip.decompress(next(REPLAY.glob("*.json.gz")).read_bytes()))
(base,) = [
    v
    for v in pilot
    if v["audit"]["snapshot"] == c.SNAPSHOT
    and v["audit"]["realm"] == int(c.REALM)
    and v["actor"]["profile_sha256"] == profile["sha256"]
]
plate = read(root, "plate", "eu", cost[0])[0]
control = read(root, "control", "eu", cost[2])[0]


def check(a, b):
    return compare(case, base, profile, a, b)


def damage(label, edit):
    a, b = deepcopy(plate), deepcopy(control)
    edit(a, b)
    try:
        check(a, b)
    except ValueError as exc:
        if str(exc) not in (case["job"], case["profile"]):
            raise
        print(label, "rejected")
    else:
        raise ValueError(f"{label} accepted")


def remove_outsider(a, b):
    ids = {v["index"] for v in a["refined"]["ranking"]}
    ranking = b["control"]["ranking"]
    ranking.remove(next(v for v in ranking if v["index"] not in ids))


c.require(check(plate, control) == original[0], "baseline")
print("baseline verified")
damage("missing_outsider", remove_outsider)
damage("same_draws", lambda a, b: b["control"].update(seed=a["refined"]["seed"]))
damage("wrong_depth", lambda a, b: b["control"].update(groups=2048))
damage("wrong_realm", lambda a, b: a["audit"].update(realm=3693))
damage("drop_candidate", lambda a, b: a["frozen"]["predictions"].pop())
damage("bad_seed", lambda a, b: a["refined"].update(seed=a["checked"]["seed"]))
damage("missing_close", lambda a, b: a["summary"].update(unresolved=False))
damage(
    "bad_contrast",
    lambda a, b: a["refined"]["ranking"][1]["vs_leader"].update(delta_dps=-0.01),
)
damage("bad_price", lambda a, b: b["control"]["ranking"][0].update(price=1))
damage("bad_gain", lambda a, b: b["control"]["ranking"][1].update(gain_pct=-10.0))
c.require(check(plate, control) == original[0], "restored")
print("restored verified")
