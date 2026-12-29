"""Only after both formula predictions exist, join on identity and every single cart."""

import csv
from hashlib import sha256
import json
from math import isclose, isfinite
from statistics import median
import sys
from pathlib import Path
from run import BASE, HERE, INPUT, cases, table

METHODS = ("fixed", "chain")


def require(ok, where):
    if not ok:
        raise ValueError(where)


def load(out):
    times = table(out / "time.csv")
    require(len(times) == 12, "launch count")
    result = {}
    for mode in METHODS:
        blob = (out / f"{mode}.jsonl").read_bytes()
        rows = list(map(json.loads, blob.splitlines()))
        require(len(rows) == 20, mode)
        result[mode] = rows
        for n in (1, 8):
            group = [v for v in times if v["method"] == mode and int(v["workers"]) == n]
            require(
                [v["trial"] for v in group] == list("012")
                and all(
                    v["digest"] == sha256(blob).hexdigest()
                    and int(v["passes"]) > 0
                    and int(v["priority_ns"]) > 0
                    for v in group
                ),
                (mode, n),
            )
    return result, times


def compare(rows, refs, job, name):
    profile = sha256((INPUT / name).read_bytes()).hexdigest()
    fixed, chain = rows
    audit = refs["audit"]
    require(profile == refs["actor"]["profile_sha256"] == audit["profile_sha256"], name)
    require(f'{audit["snapshot"]}/{audit["realm"]}/{audit["budget"]}' == job, job)
    require(
        refs["control"]["groups"] == 4096 and audit["scope"] == "fury_plain_head_chest",
        job,
    )
    full = refs["control"]["ranking"]
    n = len(full)
    require(
        n == refs["frozen"]["unique"]
        and sorted(r["index"] for r in full) == list(range(n)),
        name,
    )
    require(all(a["dps"] >= b["dps"] for a, b in zip(full, full[1:])), name)
    bought = [r["index"] for r in full if r["index"]]
    outcomes = {r["index"]: r for r in full}
    leader = full[0]["index"]
    row = dict(
        realm=audit["realm"],
        profile=name,
        unique=n,
        leader=leader,
        best_purchase=bought[0],
    )
    for method, s in zip(METHODS, rows, strict=True):
        require(
            (s["job"], s["profile"], s["digest"], s["feasible"])
            == (job, profile, audit["digest"], refs["frozen"]["feasible"]),
            method,
        )
        scores = s["scores"]
        require(
            len(scores) == len(s["carts"]) == n
            and all(isfinite(x) and x > 0 for x in scores),
            method,
        )
        for i, r in outcomes.items():
            require(s["carts"][i] == [r["price"], r["lots"]], (method, i))
        order = sorted(range(1, n), key=lambda i: (-scores[i], i))
        require(order == s["order"], method)
        top = order[:5]
        if method == "fixed":
            prediction = refs["frozen"]["predictions"]
            require(
                top == [r["index"] for r in prediction]
                and all(
                    isclose(scores[r["index"]], r["priority"], rel_tol=1e-14)
                    for r in prediction
                ),
                name,
            )
        row[method + "_ids"] = " ".join(map(str, top))
        row[method + "_rank"] = order.index(bought[0]) + 1
        row[method + "_hit"] = int(leader in [0, *top])
        row[method + "_overlap"] = len(set(top) & set(bought[:5]))
        row[method + "_loss_pp"] = full[0]["gain_pct"] - max(
            outcomes[x]["gain_pct"] for x in [0, *top]
        )
    row["changed"] = int(set(fixed["order"][:5]) != set(chain["order"][:5]))
    return row


def verify(out):
    result, times = load(out)
    refs = json.loads((BASE / "identity-replay/precision/control-11.json").read_bytes())
    for region in ("eu", "us"):
        refs.extend(
            json.loads(
                (BASE / f"precision-holdout/runs/control-{region}.json").read_bytes()
            )["actors"]
        )
    rows = [
        compare([a, b], ref, job, name)
        for a, b, ref, (job, name) in zip(*result.values(), refs, cases(), strict=True)
    ]
    return rows, times


def summary(rows, times):
    for group in (rows[:16], rows[16:], rows):
        print(
            len(group),
            "profiles",
            sum(r["unique"] for r in group),
            "vectors including equipped",
            sum(r["changed"] for r in group),
            "changed sets",
        )
        for m in METHODS:
            ranks = [r[m + "_rank"] for r in group]
            print(
                m,
                "best including keep",
                sum(r[m + "_hit"] for r in group),
                "purchase",
                sum(r <= 5 for r in ranks),
                "purchase first",
                ranks.count(1),
                "top5 intersection",
                sum(r[m + "_overlap"] for r in group),
                "max lost pp",
                max(r[m + "_loss_pp"] for r in group),
            )
    print(
        "method workers, priority ms per 20 profiles (median, min, max), process wall s, CPU s, max RSS MiB"
    )
    for mode in METHODS:
        for n in (1, 8):
            group = [v for v in times if v["method"] == mode and int(v["workers"]) == n]
            p = [float(r["priority_ns"]) / int(r["passes"]) / 1e6 for r in group]
            metrics = (
                median(p),
                min(p),
                max(p),
                median(float(r["wall_s"]) for r in group),
                median(float(r["user_s"]) + float(r["sys_s"]) for r in group),
                max(int(r["rss_kib"]) for r in group) / 1024,
            )
            print(mode, n, *(f"{v:.4f}" for v in metrics))


if __name__ == "__main__":
    rows, times = verify(Path(sys.argv[1]))
    if len(sys.argv) > 2:
        summary(rows, times)
    else:
        writer = csv.DictWriter(sys.stdout, rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
