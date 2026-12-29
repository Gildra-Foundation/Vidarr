"""Launch fresh controls after every shortlist has been persisted."""

from replay import Path, sys, cases, r
import json


def collect(exe, root):
    for name, _, _ in cases():
        rows = json.loads(next((root / name).glob("plate-0+*.json")).read_bytes())
        if len(rows) != 42 or any(
            len(row["frozen"]["predictions"]) != 5 for row in rows
        ):
            raise ValueError("shortlists")
    for name, case, _ in cases():
        r.record(
            exe,
            root / (name + "-control"),
            profiles=case.PROFILES,
            seeds=case.SEEDS,
            series=lambda: [("control", [case.CONTROLS[0]], 3)],
            memory_mib=160,
        )


if __name__ == "__main__":
    collect(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
