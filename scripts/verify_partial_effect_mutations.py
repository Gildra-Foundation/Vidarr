"""Reject altered DEV UI evidence and simulator extracts in a temporary copy."""
import argparse
import json
from pathlib import Path
import shutil
import tempfile

from gear_partial_effect_audit import audit


def verify(folder):
    previous = json.loads((folder/"smoke-before.json").read_bytes())
    audit(folder,previous)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        shutil.copytree(folder,root,dirs_exist_ok=True,ignore=shutil.ignore_patterns("*.zip"))
        for file,keys,value in (
            ("smoke-final",["api"],"down"),
            ("smoke-after",["webImage"],previous["webImage"]),
            ("ui/after",["shots",0,"scope"],None),
            ("ui/after",["shots",0,"labels"],[]),
            ("ui/after",["shots",4,"scope"],"old"),
            ("ui/after",["shots",1,"overflow"],1),
            ("ui/before",["shots",1,"errors"],["broken"]),
            ("ui/after",["shots"],[]),
            ("ui/after",["runs",0,"guestHTTP"],200),
            ("ui/after",["runs",0,"data","bestDps","gain"],0),
            ("replay",["rows",0,"old"],0),
            ("summary",["pairs"],0),
            ("seeds.jsonl",[],None),
            ("ui/after-clean-en-390-compare.png",[],None),
        ):
            path = root/(file+".json" if keys else file)
            raw = path.read_bytes()
            if keys:
                data = obj = json.loads(raw)
                for k in keys[:-1]:
                    obj = obj[k]
                obj[keys[-1]] = value
                path.write_text(json.dumps(data))
            else:
                path.write_bytes(b"")
            try:
                audit(root,previous)
            except ValueError:
                print("REJECT",file,*keys)
            else:
                raise AssertionError((file,keys))
            path.write_bytes(raw)
        audit(root,previous)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    verify(parser.parse_args().folder)
