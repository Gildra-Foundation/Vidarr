"""Reopen the declined eu90 request and guard all four previously scored requests."""

from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / "ancestral-queue"
sys.path.insert(0, str(OLD))
from queue_run import accepted, original, market, invoke, save, trace, replay, need

ORDER = market.ORDER[:5]  # 8-worker screen and control, 1-worker replay, two deeper seeds


def resolved(folder):
    yield list(original(folder))[-1]


def freeze(binary, root):
    root.mkdir()
    with TemporaryDirectory() as work:
        tmp = Path(work)
        earlier = list(accepted(tmp))
        (case,) = resolved(tmp)
        previous = json.loads((OLD / "frozen.json").read_bytes())
        refusal = json.loads((OLD / "rejected.json").read_bytes())
        need(case == refusal["case"], "unchanged eu90")
        cases = [*earlier, case]
        dest = tmp / "audit"
        result = invoke(binary, "audit", [tmp / c["profile"] for c in cases], dest)
        need(result.returncode == 0, result.stderr)
        expected = dict(
            complete_market=False, scope=replay.SCOPE, jobs=[dict(stage="frozen")] * len(cases)
        )
        need(json.loads((dest / "complete.json").read_bytes()) == expected, "freeze")
        captures = []
        for i, c in enumerate(cases):
            job = dest / str(i)
            digest = sha256((tmp / c["profile"]).read_bytes()).hexdigest()
            need(
                json.loads((job / "actor.json").read_bytes())["profile_sha256"] == digest,
                c["profile"],
            )
            captures.append(
                dict(
                    profile_sha256=digest,
                    trace=trace(job),
                    frozen=json.loads((job / "frozen.json").read_bytes()),
                )
            )
        need(captures[:-1] == previous, "earlier predictions")
        need(captures[-1]["trace"] == refusal["trace"], "eu90 offers")
        save(root / "frozen.json", captures)


def collect(binary, root):
    rows = json.loads((root / "frozen.json").read_bytes())
    need(rows[:4] == json.loads((OLD / "frozen.json").read_bytes()) and len(rows) == 5, "preflight")
    with patch.object(market, "generate", resolved):
        market.collect(binary, root / "runs", schedule=ORDER)
    with TemporaryDirectory() as work, patch.object(market, "generate", accepted):
        repeated = Path(work) / "old"
        market.collect(binary, repeated, schedule=ORDER[:2])
        for name in ("plate.json", "control.json"):
            need(
                (repeated / name).read_bytes() == (OLD / "runs" / name).read_bytes(),
                "old rankings " + name,
            )
        with (root / "previous.jsonl").open("xb") as f:
            f.write((repeated / "runs.jsonl").read_bytes())


def together(binary, root):
    with TemporaryDirectory() as work, patch.object(market, "generate", original):
        repeated = Path(work) / "four"
        market.collect(binary, repeated, schedule=ORDER[:2])
        with (root / "original.jsonl").open("xb") as f:
            f.write((repeated / "runs.jsonl").read_bytes())


if __name__ == "__main__":
    fn = {"freeze": freeze, "collect": collect, "together": together}[sys.argv[1]]
    fn(Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve())
