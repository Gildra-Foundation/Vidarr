"""Audit live partitions against exhaustive cuts and the original CLI bytes."""

import csv
from hashlib import sha256
from itertools import chain
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
REFERENCE = HERE.parent / "direct-market/runs"


def require(x, reason):
    if not x:
        raise ValueError(reason)


def expected(ids, vectors):
    # Enumerate every set of cuts, independent of the Rust suffix algorithm.
    if not ids:
        return []
    best = None
    for cuts in range(1 << (len(ids) - 1)):
        lo = 0
        total = 0
        blocks = []
        for end in range(1, len(ids) + 1):
            if end != len(ids) and not cuts & (1 << (end - 1)):
                continue
            block = ids[lo:end]
            n = len(set(chain.from_iterable(vectors[j] for j in block)))
            if n > 33 or len(block) > 32:
                break
            total += n
            blocks.append((block, n))
            lo = end
        else:
            score = total, len(blocks), [-len(b) for b, _ in blocks]
            if best is None or score < best[0]:
                best = (score, blocks)
    return best[1]


def verify(root, name):
    origin = REFERENCE / name
    raw = next(origin.glob("plate-*.json")).read_bytes()
    ranking = json.loads(raw)
    require(len(ranking) == 42, name)
    vectors = [[] for _ in ranking]
    with (HERE.parent / "plate-partition/keys.tsv").open() as f:
        for x in csv.DictReader(f, delimiter="\t"):
            if x["case"] != name:
                continue
            i = int(x["job"])
            choices = ranking[i]["checked"]["ranking"]
            t = next(v for v in choices if v["index"] == int(x["index"]))
            require(t["lots"] == [int(x["head"]), int(x["chest"])], i)
            vectors[i].append(
                tuple(
                    int(x[k])
                    for k in "strength armor bonus crit haste mastery vers".split()
                )
            )
    for i, v in enumerate(vectors):
        require(len(set(v)) == len(v) == 6 and v[0] == vectors[i % 3][0], i)
    for label, src in [("fixed", origin), ("planned", root / name)]:
        with (src / "time.csv").open() as f:
            (t,) = csv.DictReader(f)
        require(t["digest"] == sha256(raw).hexdigest(), name)
        if src == origin or root != HERE:
            require(
                next(src.glob("plate-*.json")).read_bytes() == raw, "different ranking"
            )
        obj = json.loads((src / "resources.jsonl").read_bytes())
        require(obj["complete"]["jobs"] == [x["summary"] for x in ranking], name)
        require(obj["complete"]["complete_market"] is False, "scope")
        res = obj["resources"]
        require(res["limit_bytes"] == 160 * 2**20, "limit")
        counts = []
        pending = [0] * len(ranking)
        for stage in ("verification", "refinement"):
            wanted = []
            for actor in range(3):
                ids = [
                    i
                    for i in range(actor, len(ranking), 3)
                    if stage == "verification" or "refined" in ranking[i]
                ]
                if label == "fixed":
                    for start in range(0, len(ids), 6):
                        block = ids[start : start + 6]
                        wanted.append(
                            (
                                block,
                                len(
                                    set(chain.from_iterable(vectors[i] for i in block))
                                ),
                            )
                        )
                else:
                    wanted.extend(expected(ids, vectors))
            batches = res[stage + "_batches"]
            for (ids, size), actual in zip(sorted(wanted), batches, strict=True):
                require(ids == actual["jobs"], "order or ownership")
                require(
                    actual["before"] == 6 * len(ids) and actual["candidates"] == size,
                    "work",
                )
                cost = max(res["request_bytes"][j] for j in ids)
                require(
                    actual["reserved_bytes"] == cost
                    and cost + res["shared_bytes"] <= res["limit_bytes"],
                    "reservation",
                )
                require(1 <= actual["workers"] <= 8, "grant")
                if stage == "refinement":
                    for i in ids:
                        pending[i] = actual["workers"]
            counts.append((len(wanted), sum(n for _, n in wanted)))
        require(pending == res["refinement_workers"], "sparse grants")
        cpu = float(t["user_s"]) + float(t["sys_s"])
        rss = int(t["rss_kib"]) / 1024
        require(0 < rss <= 160 and cpu > 0 and float(t["wall_s"]) > 0, "time")
        work = 4096 * (counts[0][1] + 4 * counts[1][1])
        print(
            name,
            label,
            "batches_and_candidates",
            *counts,
            "vector_groups",
            work,
            f"wall {float(t['wall_s']):.3f} CPU {cpu:.3f} RSS_MiB {rss:.3f}",
        )


if __name__ == "__main__":
    for case in ("pinned", "equipped"):
        verify(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE, case)
