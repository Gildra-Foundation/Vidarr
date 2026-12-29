"""Audit real source prices, independent streams, all indices and error bounds."""

from hashlib import sha256
import csv
import gzip
import json
from pathlib import Path
import sys
from select_cases import HERE, INPUT, REPLAY, PARAMS, select

sys.path.insert(0, str(HERE.parent / "identity-replay"))
import compare as c

ORDER = [(m, r) for m in ("plate", "control") for r in ("eu", "us")]


def read(path, mode, region, cost):
    raw = (path / f"{mode}-{region}.json").read_bytes()
    c.require(
        sha256(raw).hexdigest() == cost["digest"]
        and (mode, region) == (cost["mode"], cost["region"]),
        mode,
    )
    data = json.loads(raw)
    resources = data["resources"]
    c.require(
        resources["limit_bytes"] == 192 << 20
        and resources["profiles"] == resources["wearer_views"] == 2
        and resources["workers"] == [4, 4]
        and resources["preparations"]
        == resources["markets"]
        == resources["captures"]
        == 1,
        region,
    )
    c.require(
        resources["prepared_bytes"]
        <= resources["reserved_prepared_bytes"]
        < resources["shared_bytes"]
        < resources["limit_bytes"],
        region,
    )
    c.require(
        sum(resources["request_bytes"]) + resources["shared_bytes"]
        <= resources["limit_bytes"],
        region,
    )
    c.require(
        data["complete"]["scope"] == c.SCOPE
        and data["complete"]["complete_market"] is False,
        region,
    )
    for k in ("wall_s", "user_s", "sys_s", "rss_kib"):
        c.require(0 < float(cost[k]) < float("inf"), k)
    rows = data["actors"]
    for row, summary in zip(rows, data["complete"]["jobs"], strict=True):
        row["summary"] = summary
    c.require(len(rows) == 2, region)
    return rows


def compare(case, base, profile, scores, full):
    key, job = case["profile"], case["job"]
    snapshot, realm, budget = job.split("/")
    digest, lots, classes = c.market()
    audit = scores["audit"]
    c.require(audit == base["audit"] and scores["actor"] == base["actor"], key)
    c.require(
        sha256((INPUT / key).read_bytes()).hexdigest()
        == audit["profile_sha256"]
        == profile["sha256"]
        == scores["actor"]["profile_sha256"],
        key,
    )
    c.require(
        audit["snapshot"] == snapshot
        and audit["realm"] == int(realm)
        and audit["region"] == case["region"]
        and audit["budget"] == int(budget)
        and audit["digest"] == digest
        and audit["rows"] == len(lots) == sum(audit["audit"]["reasons"].values()),
        job,
    )
    c.require(
        scores["frozen"]["unique"] == case["unique"]
        and scores["frozen"]
        == dict(base["frozen"], seed=case["plate_seed"], groups=case["plate_groups"]),
        key,
    )
    c.verify(
        scores,
        full,
        case["plate_groups"],
        lots,
        classes,
        key,
        plate_seed=case["plate_seed"],
        control_groups=case["control_groups"],
    )
    data = c.summarize(profile, scores, full)
    shortlist = scores[data["stage"]]["ranking"]
    control = full["control"]["ranking"]
    ranked = {v["index"]: v for v in control}
    selected = {v["index"] for v in shortlist}
    for v in shortlist:
        c.require(
            all(v[k] == ranked[v["index"]][k] for k in ("index", "lots", "price")), key
        )
    # For gains relative to the same equipped set, SE(A-B) is at most
    # SE(A) + SE(B). No assumption about unknown paired covariance.
    first = control[0]

    def upper(v):
        return v["gain_pct"] - first["gain_pct"] + 3.2 * (first["se_pp"] + v["se_pp"])

    rival = max(control[1:], key=upper)
    outsider = max((v for v in control if v["index"] not in selected), key=upper)
    best = next(v for v in shortlist if v["index"])
    lead = shortlist[0]
    return dict(
        job=job,
        **data,
        short_best_purchase=best["index"],
        purchase_match=int(best["index"] == data["control_purchase"]),
        checked_leader=scores["checked"]["ranking"][0]["index"],
        short_gain_pp=lead["gain_pct"],
        short_gain_se_pp=lead["se_pp"],
        control_gain_pp=first["gain_pct"],
        control_gain_se_pp=first["se_pp"],
        control_next=control[1]["index"],
        control_gap_pp=first["gain_pct"] - control[1]["gain_pct"],
        control_rival=rival["index"],
        rival_upper_pp=upper(rival),
        outside_threat=outsider["index"],
        outside_upper_pp=upper(outsider),
    )


def audit(folder):
    cases = list(select())
    c.require(
        c.table(HERE / "cases.csv")
        == [{k: str(v) for k, v in case.items()} for case in cases],
        "case drift",
    )
    profiles = {v["profile"]: v for v in c.table(INPUT / "cases.csv")}
    (archive,) = REPLAY.glob("*.json.gz")
    pilot = json.loads(gzip.decompress(archive.read_bytes()))
    costs = c.table(folder / "time.csv")
    runs = {k: read(folder, *k, t) for k, t in zip(ORDER, costs, strict=True)}
    # The reference verifier uses module-level snapshot and seed settings.
    c.SEEDS = {k: v[0] for k, v in PARAMS.items()}
    for n, case in enumerate(cases):
        c.SNAPSHOT, c.REALM, c.BUDGET = case["job"].split("/")
        profile = profiles[case["profile"]]
        (base,) = [
            v
            for v in pilot
            if v["audit"]["snapshot"] == c.SNAPSHOT
            and v["audit"]["realm"] == int(c.REALM)
            and v["actor"]["profile_sha256"] == profile["sha256"]
        ]
        region = case["region"]
        yield compare(
            case,
            base,
            profile,
            runs[("plate", region)][n % 2],
            runs[("control", region)][n % 2],
        )


def summary(rows):
    for (
        k
    ) in "unique outsiders top5_purchase top5_with_keep leader_match purchase_match unresolved matched_purchases".split():
        print(k, sum(v[k] for v in rows))
    print("multiple control contenders", sum(v["control_contenders"] > 1 for v in rows))
    print(
        "control rival within conservative 3.2 SE",
        sum(v["rival_upper_pp"] >= 0 for v in rows),
    )
    print(
        "outside within conservative 3.2 SE",
        sum(v["outside_upper_pp"] >= 0 for v in rows),
    )
    print("maximum control regret pp", max(v["regret_pp"] for v in rows))
    print(
        "mean and maximum absolute gain deviation pp",
        sum(v["sum_abs_pp"] for v in rows) / sum(v["matched_purchases"] for v in rows),
        max(v["max_abs_pp"] for v in rows),
    )


if __name__ == "__main__":
    rows = list(audit(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "runs"))
    if len(sys.argv) == 3 and sys.argv[2] == "summary":
        summary(rows)
    else:
        writer = csv.DictWriter(sys.stdout, rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
