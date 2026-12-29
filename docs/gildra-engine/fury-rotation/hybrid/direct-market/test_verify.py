"""Corrupt persisted decisions independently of their checksums."""
from copy import deepcopy
import json
from verify import HERE, check

sample = json.loads(next((HERE / "runs/equipped").glob("plate-*.json")).read_bytes())[3]
stage = sample["refined"]
pick = sample["frozen"]["predictions"][0]["index"]


def validate(s):
    rows = s["ranking"]
    check.check_bands(
        rows,
        next(r for r in rows if r["index"] == pick),
        sample["frozen"]["width_se"],
        sample["summary"]["unresolved"],
        "bad contrast",
        s.get("contrasts"),
    )


validate(stage)
for field, value in [
    ("pair_count", 14),
    ("width_se", 1.96),
    ("unresolved", not stage["contrasts"]["unresolved"]),
    ("fixed_reference_unresolved", not stage["contrasts"]["fixed_reference_unresolved"]),
    ("index", -1),
    ("se_dps", -1),
    ("se_dps", 1e9),
    ("delta_dps", 10),
    ("leader_se", 0.0001),
    ("drop", None),
]:
    broken = deepcopy(stage)
    if field == "drop":
        del broken["contrasts"]
    elif field == "leader_se":
        broken["ranking"][0]["vs_leader"]["se_dps"] = value
    elif field in broken["contrasts"]:
        broken["contrasts"][field] = value
    else:
        broken["ranking"][1]["vs_leader"][field] = value
    try:
        validate(broken)
    except ValueError as exc:
        assert str(exc) == "bad contrast"
        print("rejected", field, value)
    else:
        raise AssertionError(field)
