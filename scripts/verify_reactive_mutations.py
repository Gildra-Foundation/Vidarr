"""Negative controls for the stored DEV report and the offline event verifier."""
import argparse
import json
from pathlib import Path
import shutil
import sys
import tempfile

from gear_reactive_audit import audit, read

sys.path.insert(0,str(Path(__file__).resolve().with_name("forever-auction")))
from verify_incoming_events import validate


def reject(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("Corruption accepted")


def verify(source):
    audit(source)
    events = read(source,"events")
    for row in events:
        validate(row)
        for key in ("enemyDamage","blocks","damage","procs","mana"):
            replacement = 0 if row[key] else ({"wrong":1} if key=="damage" else 1)
            reject(lambda:validate(row | {key:replacement}))
    print("PASS",len(events)*5,"invalid event counters")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)/"report"
        shutil.copytree(source,folder,ignore=shutil.ignore_patterns("*.zip"))
        for name,change in [
            ("tank-after",lambda r:r.update(native={})),
            ("after/belt",lambda r:r["native"].update(noIncomingMelee=False)),
            ("after/belt-fury",lambda r:r["native"].update(gain=0)),
            ("after/gloves",lambda r:r["bestDps"]["changes"][0].update(item={"id":18326})),
            ("after/chest",lambda r:r.update(domainExhausted=False)),
            ("after/chest-fury",lambda r:r.update(slots=[7])),
            ("replay",lambda r:r.pop("belt")),
            ("ui/forever-reactive-dev",lambda r:r["rows"][0].update(text="")),
            ("ui/forever-reactive-dev",lambda r:r["rows"][1].update(overflow=5)),
            ("ui/forever-reactive-dev",lambda r:r["rows"].pop()),
        ]:
            path = folder/(name+".json")
            original = path.read_bytes()
            data = json.loads(original)
            change(data)
            path.write_text(json.dumps(data))
            reject(lambda:audit(folder))
            path.write_bytes(original)
            print("REJECT",name)
        audit(folder)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    verify(parser.parse_args().folder)
