"""Integration test against independently changed item records in both native engines."""
import argparse
import json
import tempfile
from pathlib import Path

from calibrate import Scorer, preset

BASE_RING = 91000001
STRONG_RING = 91000002


def check_engine(bundle, data, spec):
    engine, profile = preset(data, spec)
    profile.update(iterations=96, seed=121121, duration=120)
    if engine == "paladin":
        profile["gear"].update(finger1=BASE_RING, finger2=BASE_RING)
        slot = "finger2"
    else:
        for record in profile["gear_slots"]:
            if record["slot"] in ("Finger 1", "Finger 2"):
                record["id"] = BASE_RING
        slot = "Finger 2"
    with Scorer(bundle, data) as scorer:
        control = scorer.score(engine, profile)
        boosted = scorer.score(engine, profile, dict(slot=slot, stat="strength", amount=10))
        if engine == "paladin":
            profile["gear"][slot] = STRONG_RING
        else:
            next(row for row in profile["gear_slots"] if row["slot"] == slot)["id"] = STRONG_RING
        equipped = scorer.score(engine, profile)
        if boosted["scores"] == control["scores"]:
            raise AssertionError(f"{spec} positive control yielded no change")
        if boosted["scores"] != equipped["scores"] or boosted["stats"] != equipped["stats"]:
            raise AssertionError(f"{spec} gear probe differs from equipping the +10 item")
        try:
            scorer.score(engine, profile, dict(slot="unoccupied", stat="strength", amount=1))
        except ValueError as exc:
            if "empty or absent" not in str(exc):
                raise
        else:
            raise AssertionError("Invalid probe silently returned a weight")
        if scorer.score(engine, profile)["scores"] != equipped["scores"]:
            raise AssertionError("Subsequent simulation changed after a rejected request")


def verify(bundle):
    with tempfile.TemporaryDirectory() as working:
        data = Path(working)
        source = bundle / "data"
        for p in source.glob("*.json"):
            if p.name != "items.json":
                (data / p.name).symlink_to(p.resolve())
        items = json.loads((source / "items.json").read_text())
        for item_id, strength in ((BASE_RING, 5), (STRONG_RING, 15)):
            assert all(row["id"] != item_id for row in items["items"])
            items["items"].append(dict(id=item_id, name=f"Test ring {item_id}", slot="Finger",
                equipSlots=["finger1","finger2"], stats=dict(strength=strength), effects=[]))
        (data / "items.json").write_text(json.dumps(items))
        for spec in ("warrior-fury", "paladin-retribution"):
            check_engine(bundle, data, spec)
            print(f"{spec}: all 96 paired fights match the independent ring replacement")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    verify(parser.parse_args().bundle)
