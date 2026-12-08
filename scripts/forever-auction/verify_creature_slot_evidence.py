"""Reject tampering with paired, independently collected simulation results."""

import argparse
import json
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from verify_creature_slots import require, review


def test(database, bundle, reports):
    ref = "ref-11628.json"
    sim = "native-mage-fire.json"
    expected = (reports / "conditional-slots.json").read_bytes()
    rejected = []
    with TemporaryDirectory() as root:
        path = Path(root)
        for mask in ("ref-*.json", "native-*.json"):
            for f in reports.glob(mask):
                copyfile(f, path / f.name)
        review(database, bundle, path)
        result = path / "conditional-slots.json"
        require(result.read_bytes() == expected, "Clean copy differs")
        result.unlink()

        def fail(name):
            try:
                review(database, bundle, path)
            except ValueError as exc:
                require(not result.exists(), "Rejected report published")
                rejected.append({"case": name, "error": str(exc)})
                return
            raise AssertionError(name)

        for filename in (ref, sim):
            file = path / filename
            file.unlink()
            fail("missing " + filename)
            copyfile(reports / filename, file)
            extra = path / filename.replace("-", "-old-")
            copyfile(file, extra)
            fail("unexpected " + filename)
            extra.unlink()
        for filename, name, change in (
            (ref, "reference revision", lambda r: r.update(reference="")),
            (sim, "native revision", lambda r: r.update(native="")),
            (ref, "catalog", lambda r: r.update(catalog="")),
            (sim, "duration", lambda r: r.update(seconds=119)),
            (ref, "iterations", lambda r: r.update(iterations=749)),
            (sim, "seed", lambda r: r.update(seed=0)),
            (ref, "item", lambda r: r["rows"][0].update(id=11629)),
            (ref, "slot", lambda r: r["rows"][0].update(slot="off_hand")),
            (ref, "equipped", lambda r: r["rows"][0].update(old={})),
            (ref, "route", lambda r: r["rows"][0].update(routes=[])),
            (ref, "bonus", lambda r: r["rows"][0].update(bonus={})),
            (ref, "inactive", lambda r: r["rows"][0].update(disabled="0" * 64)),
            (ref, "active", lambda r: r["rows"][0].update(different=0)),
            (ref, "error", lambda r: r["rows"][0].update(error=-1)),
            (ref, "gain", lambda r: r["rows"][0].update(gain=False)),
            (sim, "duplicate", lambda r: r["rows"].append(r["rows"][0])),
            (sim, "truncated", lambda r: r["rows"].pop()),
            (sim, "active flag", lambda r: r["rows"][0].update(active=0)),
            (sim, "target", lambda r: r["rows"][0].update(creature=6)),
            (sim, "DPS", lambda r: r["rows"][0].update(dps=True)),
            (sim, "preset", lambda r: r["rows"][0].update(spec="warrior-fury")),
            (sim, "record", lambda r: r["rows"][0].update(record="0" * 64)),
            (sim, "stats", lambda r: r["rows"][0].update(stats={})),
            (sim, "measurement", lambda r: r["rows"][0].update(observed="0" * 64)),
            (sim, "input probe", lambda r: r["rows"][0].update(probe="0" * 64)),
        ):
            data = json.loads((reports / filename).read_bytes())
            change(data)
            (path / filename).write_text(json.dumps(data))
            fail(name)
            copyfile(reports / filename, path / filename)
        review(database, bundle, path)
        require(result.read_bytes() == expected, "Restored copy differs")
    (reports / "conditional-negative.json").write_text(
        json.dumps(rejected, indent=2) + "\n"
    )
    print(len(rejected), "rejected")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database", "bundle", "reports"):
        parser.add_argument("--" + name, required=True, type=Path)
    test(**vars(parser.parse_args()))
