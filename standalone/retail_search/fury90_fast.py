"""Resolve static auction items locally. Ask M70 for effects and uncovered cases."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from hashlib import sha256
import json
from pathlib import Path
from .fury81_probe import batch
from .fury90_import import archive
from .fury90_market import changes
from .fury90_market_join import METADATA, owned
from .fury_build import Native

FIELDS = (
    "id",
    "ilevel",
    "required_level",
    "item_class",
    "item_subclass",
    "inventory_type",
    "quality",
    "gildra_applied_stats_v1",
    "gildra_weapon",
    "gildra_no_item_effects",
    "socket_colors",
    "socket_bonus_id",
    "unique_equipped",
    "set_id",
    "required_profession_id",
    "required_profession_rank",
    "unknown_bonus_count",
    "redirected_stats_known",
    "content_tuning_known",
    "gildra_metadata_version",
)


def reference_rows(binary, requests, workers, executor=None):
    template = archive()[0].split("\n", 1)[1]
    pages = [requests[i : i + 64] for i in range(0, len(requests), 64)]
    with (
        nullcontext(executor) if executor else ThreadPoolExecutor(max_workers=workers)
    ) as pool:
        for page in pool.map(lambda rows: batch(binary, template, rows), pages):
            yield from page


def merge(requests, static, probed):
    probes = iter(probed)
    for change, item in zip(requests, static, strict=True):
        if item is None:
            native = next(probes, None)
            if not native or native["change"] != change or "item" not in native:
                raise ValueError("unresolved or mismatched native item")
            item = native["item"]
        elif (
            item["gildra_no_item_effects"] is not True
            or item.get("gildra_item_spells_v1")
            or item.get("gildra_item_handlers_v1")
        ):
            raise ValueError("dynamic item on static path")
        if item["id"] != change["itemId"]:
            raise ValueError("different item")
        yield dict(change=change, item=item)
    if next(probes, None) is not None:
        raise ValueError("extra probe")


def probe(root, folder, workers, exe, *, executor=None):
    from .fury90_allocations import resolve

    binary = Native.ENCHANTS.executable(root)
    Native.ENCHANTS.verify(binary)
    requests = changes(folder)
    static = resolve(root, folder, exe)
    missing = [k for k, v in zip(requests, static, strict=True) if v is None]
    print("static", len(static) - len(missing), "native", len(missing), flush=True)
    tmp = folder / "metadata.tmp"
    with tmp.open("x") as f:
        for row in merge(
            requests, static, reference_rows(binary, missing, workers, executor)
        ):
            print(json.dumps(row, separators=(",", ":")), file=f)
    tmp.replace(folder / "metadata.jsonl")


def crosscheck(source, replay):
    original = Path(source).read_bytes()
    if sha256(original).hexdigest() != METADATA:
        raise ValueError("unverified native item metadata")
    alternate = Path(replay).read_bytes()
    count = 0
    for a, b in zip(
        map(json.loads, original.splitlines()),
        map(json.loads, alternate.splitlines()),
        strict=True,
    ):
        if a["change"] != b["change"]:
            raise ValueError("different physical requests")
        actual, model = a["item"], b["item"]
        for field in FIELDS:
            if actual.get(field) != model.get(field):
                raise ValueError(
                    (actual["id"], field, actual.get(field), model.get(field))
                )
        if not actual["gildra_no_item_effects"] and actual != model:
            raise ValueError("native effect lost")
        count += 1
    return count, sha256(alternate).hexdigest()


def ownership(folder):
    # No historical auction answers or per-offer flags on this path.
    data = dict(owned=owned(False), links={})
    (folder / "links.json").write_text(
        json.dumps(data, separators=(",", ":"), sort_keys=True) + "\n"
    )


def check_eligible(source, replay):
    from .fury90_inputs import ELIGIBLE, FAST_ELIGIBLE, verified

    rows = verified(source, ELIGIBLE)
    candidate = verified(replay, FAST_ELIGIBLE)
    for a, b in zip(rows, candidate, strict=True):
        for row in a["candidates"]:
            row.update(m69=False, m69SameOrder=False)
        if a != b:
            raise ValueError("market eligibility changed")
