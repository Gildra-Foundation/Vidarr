"""Enumerate controlled MID2 set gains and losses independently of market search."""

from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys
from .mixed import FIELDS, MANIFEST, WORKERS, measure

CASES = {
    "mage": (
        64,
        8,
        "Mage_Frost",
        610000000,
        (
            "ornaments_of_the_eternal_coil,id=268241",
            "hoarded_harvest_wrap,id=251147",
            "grasps_of_the_eternal_shadow,id=268243",
            "initiates_sacrificial_tights,id=268236",
        ),
    ),
    "rogue": (
        259,
        4,
        "Rogue_Assassination",
        620000000,
        (
            "somber_spaulders,id=251223",
            "war_trial_vestments,id=251159",
            "gauntlets_of_fevered_defense,id=251124",
            "coiled_hex_legguards,id=268225",
        ),
    ),
    "hunter": (
        254,
        3,
        "Hunter_Marksmanship",
        630000000,
        (
            "soulslither_spaulders,id=268231",
            "awoken_dreadfang_cuirass,id=271876",
            "galerattle_gauntlets,id=193752",
            "cuisses_of_the_uncoiled_union,id=268237",
        ),
    ),
}
SLOTS = dict(
    HEAD="head", SHOULDER="shoulders", CHEST="chest", HANDS="hands", LEGS="legs"
)


def scenario(profiles, name):
    spec, cls, tag, seed, off = CASES[name]
    profile = profiles / f"MID2_{tag}.simc"
    tier = {
        line.split("=")[0]: ",".join(line.split("=", 1)[1].split(",")[:2])
        for line in profile.read_text().splitlines()
        if line.split("=")[0] in SLOTS.values()
    }
    low = [12854, 13335]
    high = [13335, 13848]
    base = {
        k: v + ",bonus_id=12854/13335"
        for k, v in dict(tier, hands=off[2], legs=off[3]).items()
    }
    market = dict(budgetCopper=100000, auctions=[], regional=dict(auctions=[]))
    axes = {k: [None] for k in SLOTS}
    for i, (slot, item, bonus, price) in enumerate(
        [
            ("SHOULDER", off[0], high, 20000),
            ("CHEST", off[1], high, 25000),
            ("HANDS", tier["hands"], low, 35000),
            ("LEGS", tier["legs"], low, 40000),
            ("HANDS", off[2], high, 30000),
        ],
        501,
    ):
        market["auctions"].append(
            dict(
                id=i,
                item=dict(id=int(item.split("id=")[1]), bonus_lists=bonus),
                buyout=price,
                quantity=1,
            )
        )
        axes[slot].append((i, item + ",bonus_id=" + "/".join(map(str, bonus)), price))
    rows = []
    for combo in product(*axes.values()):
        picked = {k: v for k, v in zip(axes, combo) if v}
        cost = sum(v[2] for v in picked.values())
        if cost <= market["budgetCopper"]:
            rows.append(
                dict(
                    cost=cost,
                    gear={**base, **{SLOTS[k]: v[1] for k, v in picked.items()}},
                    purchases={k: v[0] for k, v in picked.items()},
                    gem=0,
                )
            )
    return (
        profile,
        seed,
        dict(
            spec=spec,
            classId=cls,
            specSlug=tag.split("_")[1].lower(),
            selectedSlots=list(SLOTS),
            profile=profile.name,
            sha256=sha256(profile.read_bytes()).hexdigest(),
            market=market,
            build=MANIFEST["build"],
            revision=MANIFEST["revision"],
            workers=WORKERS,
            rows=rows,
        ),
    )


if __name__ == "__main__":
    binary, profiles, out = map(lambda p: Path(p).resolve(), sys.argv[1:4])
    for name in sys.argv[4:] or CASES:
        profile, seed, result = scenario(profiles, name)
        for report in measure(
            binary, profile, result, seed, name, SLOTS, FIELDS + ["set_id"]
        ):
            (out / f"tier_{name}.json").write_text(
                json.dumps(report, indent=2, allow_nan=False) + "\n"
            )
