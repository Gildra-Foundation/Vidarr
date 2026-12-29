"""Inject corruptions after digest validation. Never edit archived inputs."""

from copy import deepcopy
from functools import cache
import json
from audit import verify_case, source
from run import HERE, METHODS, cases, SEEDS

out = HERE / "runs"
case = next(cases())
orders = [json.loads((out / f"{m}.jsonl").read_text().splitlines()[0]) for m in METHODS]
actor = json.loads((out / "control-eu.json").read_bytes())["actors"][0]
source.market = cache(source.market)  # Single pinned market in this test.


def check(pair, ref):
    return verify_case(pair, case, ref, 192, SEEDS["eu"])


check(orders, actor)
for label in (
    "seed",
    "depth",
    "profile",
    "raw rows",
    "fixed price",
    "chain order",
    "sixth price",
    "outsider missing",
    "impossible gain",
    "negative SE",
    "contender",
):
    pair, ref = deepcopy((orders, actor))
    ranking = ref["control"]["ranking"]
    if label == "seed":
        ref["control"]["seed"] += 1
    elif label == "depth":
        ref["control"]["groups"] += 1
    elif label == "profile":
        pair[1]["profile"] = pair[1]["digest"]
    elif label == "raw rows":
        ref["audit"]["rows"] += 1
    elif label == "fixed price":
        pair[0]["carts"][pair[0]["order"][0]][0] += 1
    elif label == "chain order":
        picks = pair[1]["order"]
        picks[4], picks[5] = picks[5], picks[4]
    elif label == "sixth price":
        pair[1]["carts"][pair[1]["order"][5]][0] += 1
    elif label == "outsider missing":
        pooled = {0, *pair[0]["order"][:5], *pair[1]["order"][:5]}
        ranking.remove(next(v for v in ranking if v["index"] not in pooled))
    elif label == "impossible gain":
        ranking[0]["gain_pct"] += 1
    elif label == "negative SE":
        ranking[0]["se_pp"] = -1
    elif label == "contender":
        ranking[0]["contender"] = False
    try:
        check(pair, ref)
    except ValueError:
        print("rejected", label)
    else:
        raise AssertionError(label)
