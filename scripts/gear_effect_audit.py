"""Cross-check browser artifacts against the separately replayed WoWSims controls."""

import json
from pathlib import Path

from gear_hand_audit import SCREENS, digest

REGISTRY = (
    Path(__file__).resolve().parents[1]
    / "apps/web/data/wow/forever/picker-effects.json"
)
PHRASES = {
    "ru": {"next": "новой вещи", "old": "надетой вещи", "both": "обеих вещей"},
    "en": {"next": "new item", "old": "equipped item", "both": "both items"},
}


def valid(before, after, replay, registry, smoke, root):
    # The independent replay script measures the complete candidate domain.
    # Pin its input and result so two matching but altered captures cannot pass.
    if not (
        [
            row | {"data": row["data"] | {"revision": smoke["foreverWorker"]}}
            for row in before["runs"]
        ]
        == after["runs"]
        and digest(before["runs"])
        == "bb49669d8dc6f8389100627f42db3ae932cdba58a1fda5a0f3d2dcde7c18b663"
        and digest(replay)
        == "b9dff2a13ad4049d4b966f477346bc69c76c2559ab85d48f1a4005b21873b4fd"
        and registry == json.loads(REGISTRY.read_bytes())
        and digest(registry)
        == "4d0529a2d5a90c860bc695e027403fb030200605c7e04cb13bb9c131f3ed4f72"
    ):
        return False
    unknown = set(registry["unverified"])
    scopes = {}
    saved = 0
    for run in after["runs"]:
        data = run["data"]
        if (
            data["engineRevision"] != registry["engine"]
            or data["revision"] != smoke["foreverWorker"]
        ):
            return False
        (swap,) = data["bestDps"]["changes"]
        old = swap["oldItem"].get("id") in unknown
        new = swap["item"]["id"] in unknown
        saved += int(old or new)
        side = "both" if old and new else "old" if old else "next" if new else None
        scopes[run["name"]] = (side, saved)
    for phase, document in (("before", before), ("after", after)):
        missing = {(k, lang, width) for k in scopes for lang, width in SCREENS}
        for shot in document["shots"]:
            name, lang, width = key = shot["name"], shot["lang"], shot["width"]
            if key not in missing:
                return False
            missing.remove(key)
            scope, count = scopes[name] if phase == "after" else (None, 0)
            label = "Эффект не проверен" if lang == "ru" else "Unverified effect"
            if (
                shot.get("labels", []) != [label] * count
                or shot["scope"] != scope
                or shot["saved"] != count
                or shot["errors"] != []
                or shot["overflow"] != 0
            ):
                return False
            text = shot["text"]
            if scope:
                if (
                    not isinstance(text, str)
                    or "DPS" not in text
                    or PHRASES[lang][scope] not in text
                ):
                    return False
            elif text is not None:
                return False
            for suffix in ("", "-compare") if name == "clean" else ("",):
                path = (
                    root
                    / "effect-searches"
                    / f"{phase}-{name}-{lang}-{width}{suffix}.png"
                )
                with path.open("rb") as f:
                    header = f.read(24)
                if (
                    header[:8] != b"\x89PNG\r\n\x1a\n"
                    or not 0 < int.from_bytes(header[16:20], "big") <= width
                    or int.from_bytes(header[20:24], "big") < 100
                    or path.stat().st_size < 4000
                ):
                    return False
        # Each phase must include every view, including the control without a notice.
        if missing:
            return False
    return True
