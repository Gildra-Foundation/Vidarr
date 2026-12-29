"""One catalog per process and the same sixteen exact input profiles."""

from hashlib import sha256
import json
from pathlib import Path
import runpy
from statistics import median
import subprocess as sp
import sys
import tempfile

HERE = Path(__file__).resolve().parent
CASES = [("eu-20261224", 1403), ("us-20261225", 127)]
ORDER = ["shared", "single", "single", "shared", "shared", "single"]


def build(exe):
    deps = runpy.run_path(str(HERE.parent / "refine-workers/mutations.py"))[
        "dependencies"
    ]()
    sp.run(
        ["rustc", "--edition=2021", "-O", *deps, HERE / "probe.rs", "-o", exe],
        check=True,
    )


def record(out, exe):
    sys.path.insert(0, str(HERE.parent / "cold"))
    from measure import DATA, FIX, measure

    out.mkdir()
    with (out / "runs.jsonl").open("x") as stream:
        for name, realm in CASES:
            file = out / f"{name}.jsonl"
            for method in ORDER:
                raw, t = measure([exe, DATA, FIX, name, str(realm), method])
                if not file.exists():
                    file.write_bytes(raw)
                if file.read_bytes() != raw:
                    raise ValueError(f"{name} differs")
                print(
                    json.dumps(
                        dict(
                            name=name,
                            method=method,
                            sha256=sha256(raw).hexdigest(),
                            **t,
                        )
                    ),
                    file=stream,
                    flush=True,
                )


def verify(src):
    trials = [
        json.loads(line) for line in (src / "runs.jsonl").read_text().splitlines()
    ]
    if [(t["name"], t["method"]) for t in trials] != [
        (name, m) for name, _ in CASES for m in ORDER
    ]:
        raise ValueError("order")
    for name, realm in CASES:
        raw = (src / f"{name}.jsonl").read_bytes()
        rows = list(map(json.loads, raw.splitlines()))
        if len(rows) != 16 or len({(x["race"], x["level"]) for x in rows}) != 16:
            raise ValueError("identities")
        if len({x["digest"] for x in rows}) != 1 or any(
            x["rows"] != sum(x["audit"]["reasons"].values()) for x in rows
        ):
            raise ValueError("capture")
        print(
            name,
            realm,
            rows[0]["rows"],
            "rows",
            sum(x["bytes"] for x in rows),
            "retained bytes",
        )
        for method in ("single", "shared"):
            group = [t for t in trials if t["name"] == name and t["method"] == method]
            if any(t["sha256"] != sha256(raw).hexdigest() for t in group):
                raise ValueError("digest")
            wall = [float(t["wall_s"]) for t in group]
            cpu = [float(t["user_s"]) + float(t["sys_s"]) for t in group]
            rss = max(t["max_rss_kib"] for t in group) / 1024
            print(
                method,
                f"wall {median(wall):.3f} [{min(wall):.3f},{max(wall):.3f}] CPU {median(cpu):.3f} peak_MiB {rss:.3f}",
            )


if __name__ == "__main__":
    if len(sys.argv) > 1:
        dest = Path(sys.argv[1])
        with tempfile.TemporaryDirectory() as work:
            exe = Path(work) / "probe"
            if len(sys.argv) > 2:
                exe = Path(sys.argv[2]).resolve()
            else:
                build(exe)
            record(dest, exe)
    else:
        dest = HERE / "runs"
    verify(dest)
