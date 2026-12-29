"""Exercise audit guards on isolated, well-formed record substitutions."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
import sys
import decisions


def audit(root):
    with redirect_stdout(StringIO()):
        decisions.check(root)


def corrupt(original, name, filename, edit):
    with TemporaryDirectory() as work:
        clone = copytree(original, Path(work) / "trial")
        dest = clone / filename
        before = dest.read_text()
        rows = [json.loads(r) for r in before.splitlines()]
        edit(rows)
        if rows == [json.loads(r) for r in before.splitlines()]:
            raise RuntimeError("unchanged " + name)
        dest.write_text("".join(json.dumps(r) + "\n" for r in rows))
        try:
            audit(clone)
        except ValueError as exc:
            print(name, "detected", str(exc)[:65])
        else:
            raise RuntimeError("missed " + name)


if __name__ == "__main__":
    root = Path(sys.argv[1])
    audit(root)
    print("baseline clean")
    for name, edit in [
        ("other-profile", lambda a: a[0][0]["case"].update(level="90")),
        ("remove-pick", lambda a: a[0][1]["frozen"]["predictions"].pop()),
        (
            "another-price",
            lambda a: a[0][1]["frozen"]["predictions"][0].update(price=1),
        ),
        ("slot-mask", lambda a: a[0][2]["trace"]["offers"][0].__setitem__(4, 0)),
        ("drop-offer", lambda a: a[0][3]["trace"]["offers"].pop()),
        ("trace", lambda a: a[0][3]["trace"].update(decisions="0" * 64)),
    ]:
        corrupt(root, name, "frozen.json", edit)
    corrupt(
        root,
        "worker-budget",
        "runs/repeats.jsonl",
        lambda a: a[0]["resources"].update(workers=[2, 2, 2, 2]),
    )
    corrupt(
        root,
        "control-digest",
        "runs/runs.jsonl",
        lambda a: a[1].update(digest="0" * 64),
    )
    audit(root)
    print("restored clean")
