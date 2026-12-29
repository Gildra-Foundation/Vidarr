"""Exercise semantic checks even after bypassing evidence-file digests."""

from copy import deepcopy
from verify import BLOCKS, reference, read, receipts, validate

proof = receipts()
ref = reference()


def damage(name, edit, block="results"):
    meta, trial = read(block)
    actor = deepcopy(proof)
    edit(meta, trial, actor)
    try:
        validate(block, (meta, trial), ref, actor)
    except ValueError:
        print(name, "rejected")
    else:
        raise ValueError(f"{name} accepted")


for name in BLOCKS:
    validate(name, read(name), ref, proof)
    print(name, "verified")
damage("wrong_seed", lambda m, t, a: m.update(seed=2912066017))
damage("groups", lambda m, t, a: m.update(groups=192))
damage("order", lambda m, t, a: m.update(order_sha256=m["carts_sha256"]))
damage("wrong_price", lambda m, t, a: m["gear"][1].update(price=0))
damage("wrong_slot", lambda m, t, a: m["gear"][1]["lots"].reverse())
damage("wrong_ratings", lambda m, t, a: a[66]["equipped_stats"][0].__setitem__(4, 0))
damage("dropped_rival", lambda m, t, a: t["rows"].pop(), "extra")
damage(
    "inverted_gap",
    lambda m, t, a: t["rows"][1].update(delta_dps=-t["rows"][1]["delta_dps"]),
)
damage(
    "paired_se",
    lambda m, t, a: t["rows"][1].update(se_dps=t["rows"][1]["se_dps"] * 1.01),
    "extra",
)
damage("ambiguous", lambda m, t, a: t.update(unresolved=not t["unresolved"]))
for name in BLOCKS:
    validate(name, read(name), ref, proof)
    print(name, "restored")
