"""Reject swapped labels, invalid evidence and cross-release drift."""
import argparse
import json
from pathlib import Path
import shutil
import tempfile

from gear_opposite_audit import audit
from gear_regen_audit import read


def verify(folder):
    previous = read(folder,"smoke-before")
    audit(folder,previous)
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        shutil.copytree(folder,root,dirs_exist_ok=True,ignore=shutil.ignore_patterns("*.zip"))
        path = root/"ui/forever-stationary-dev.json"
        original = path.read_bytes()
        for index,keys,value in (
            (0,("rows",0,"summary"),"Проверка на примере ForeverSims"),
            (1,("rows",0,"summary"),"В примере ForeverSims DPS ниже"),
            (0,("rows",2,"summary"),""),
            (1,("rows",3,"overflow"),1),
            (0,("foreignGuestHTTP",),200),
            (0,("native","gain"),0),
            (1,("bestDps","gainStandardError"),100),
            (1,("scored",),0),
        ):
            data = json.loads(original)
            row = data[index]
            for k in keys[:-1]:
                row = row[k]
            if row[keys[-1]]==value:
                raise ValueError("No replacement")
            row[keys[-1]] = value
            path.write_text(json.dumps(data))
            try:
                audit(root,previous)
            except ValueError:
                print("REJECT",index,keys)
            else:
                raise AssertionError(keys)
        path.write_bytes(original)
        audit(root,previous)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    verify(parser.parse_args().folder)
