"""Encode exact auction variants with the original modifier order."""


def encode(change):
    fields = ["gildra_candidate", f"id={change['itemId']}", "source=local"]
    if change.get("contextId"):
        fields.append(f"context={change['contextId']}")
    mods = {m["type"]: m["value"] for m in change.get("modifiers", [])}
    if len(mods) != len(change.get("modifiers", [])) or set(mods) - {
        9,
        28,
        29,
        30,
        *range(38, 52),
    }:
        raise ValueError("unverified modifier")
    if 9 in mods:
        if not 1 <= mods[9] <= 90:
            raise ValueError("unverified drop level")
        fields.append(f"drop_level={mods[9]}")
    if 28 in mods:
        fields.append(f"content_tuning={mods[28]}")
    stats = [str(mods[t]) for t in (29, 30) if t in mods]
    if stats:
        fields.append("crafted_stats=" + "/".join(stats))
    if change.get("bonusIds"):
        fields.append("bonus_id=" + "/".join(map(str, change["bonusIds"])))
    return ",".join(fields)
