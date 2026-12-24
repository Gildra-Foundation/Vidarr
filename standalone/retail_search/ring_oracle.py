"""Small independent exhaustive check for unique ring fixtures without modifiers."""

from itertools import product


def enumerate_pairs(market, owned):
    by_variant = {}
    counts = dict(bid_only=0, over_budget=0, affordable=0)
    for lot in market["auctions"]:
        item = lot["item"]
        if item.get("context") or item.get("modifiers") or item.get("pet_species_id"):
            raise ValueError("Unsupported oracle input")
        if "buyout" not in lot:
            counts["bid_only"] += 1
            continue
        if lot["buyout"] > market["budgetCopper"]:
            counts["over_budget"] += 1
            continue
        counts["affordable"] += 1
        identity = (item["id"], tuple(sorted(item.get("bonus_lists", []))))
        by_variant.setdefault(identity, []).append(lot)
    # A unique ring cannot be bought twice. Only the cheapest whole lot for
    # each exact variant can improve the bill for a fixed pair of effects.
    choices = [None] + [
        min(group, key=lambda x: (x["buyout"], x["id"]))
        for group in by_variant.values()
    ]
    pairs = {}
    for pair in product(choices, repeat=2):
        ids = [
            lot["item"]["id"] if lot else base
            for lot, base in zip(pair, owned, strict=True)
        ]
        cost = sum(lot["buyout"] for lot in pair if lot)
        if ids[0] != ids[1] and cost <= market["budgetCopper"]:
            pairs[tuple(lot["id"] if lot else 0 for lot in pair)] = cost
    return pairs, counts


def check_screen(market, catalog, screens, assembly):
    slots = ("FINGER_1", "FINGER_2")
    owned = {item["slotType"]: item["itemId"] for item in catalog["loadout"]}
    expected, counts = enumerate_pairs(market, [owned[slot] for slot in slots])
    if (
        assembly["intake"]["total"] != sum(counts.values())
        or assembly["intake"]["bidOnly"] != counts["bid_only"]
        or assembly["overBudget"] != counts["over_budget"]
    ):
        raise ValueError("Intake mismatch")
    raw = {lot["id"]: lot for lot in market["auctions"]}
    actual = {}
    for entry in screens:
        bill = entry["receipt"]["result"]
        selected = {p["slotType"]: p for p in bill["purchases"]}
        key = tuple(selected[s]["auctionId"] if s in selected else 0 for s in slots)
        if key in actual or len(bill["purchases"]) != sum(bool(i) for i in key):
            raise ValueError("Repeated loadout or slot")
        actual[key] = bill["totalCopper"]
        for slot, p in selected.items():
            lot = raw[p["auctionId"]]
            if (
                p["quantity"] != lot["quantity"]
                or p["lotCostCopper"] != lot["buyout"]
                or p["bonusIds"] != sorted(lot["item"].get("bonus_lists", []))
                or p["itemId"] != lot["item"]["id"]
                or p["contextId"] != 0
                or p["modifiers"]
            ):
                raise ValueError("Physical lot mismatch")
            item = catalog["metadata"][p["variantKey"]]
            gear = entry["gear"]["finger" + slot[-1]]
            raw_encoding = item["name"] + ",id=" + str(p["itemId"])
            if p["bonusIds"]:
                raw_encoding += ",bonus_id=" + "/".join(map(str, p["bonusIds"]))
            if (
                gear != raw_encoding
                or gear != item["encoded_item"]
                or p["itemLevel"] != item["ilevel"]
                or p["itemId"] != item["id"]
            ):
                raise ValueError("Simulated item does not match purchase")
    if expected != actual:
        raise ValueError(
            f"Different feasible purchases: {expected.items() ^ actual.items()}"
        )
