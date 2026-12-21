"""Reject rollback, unrelated gate edits and substituted variants in the healer archive."""
import argparse
import json
from pathlib import Path
import shutil
import tempfile

from gear_checkpoint import healer_routes

CASES = (
    ("matrix-check", ("checks","raidDrops"), "pass"),
    ("matrix-check", ("sha256","healer-swaps"), "invalid"),
    ("healer-routes", ("version",), 1),
    ("healer-routes", ("rows",0,"itemId"), 0),
    ("conditions", ("profiles",0,"rows",0,"itemId"), 1),
    ("echo", ("rows",0,"change"), 1),
)


def verify(root):
    historical = json.loads((root/"holy-dev/gear-gates.json").read_bytes())
    name = "retail-healer-conditions-dev"
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)/name
        folder.mkdir()
        for key in ("healer-swaps","healer-routes","matrix-check","conditions","echo"):
            shutil.copyfile(root/name/(key+".json"), folder/(key+".json"))
        healer_routes(folder.parent, historical)
        for document, keys, replacement in CASES:
            path = folder/(document+".json")
            raw = path.read_bytes()
            data = json.loads(raw)
            row = data
            for key in keys[:-1]:
                row = row[key]
            if row[keys[-1]] == replacement:
                raise ValueError(f"Unchanged control in {document} {keys}")
            row[keys[-1]] = replacement
            path.write_text(json.dumps(data))
            try:
                healer_routes(folder.parent, historical)
            except ValueError as error:
                print("REJECT", document, keys, error)
            else:
                raise ValueError(f"Accepted change in {document} {keys}")
            finally:
                path.write_bytes(raw)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    verify(parser.parse_args().root)
