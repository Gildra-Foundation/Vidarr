"""Independent ForeverSims sensitivity check for passive drops on its own presets."""
from contextlib import contextmanager
import json
from pathlib import Path
import statistics
from tempfile import TemporaryDirectory

from auctions import equipment, with_gear, EquipLimits
from calibrate import Scorer, SLOTS, paired, preset
from inventory import FOREVERSIMS
from market_stats import market_components
from player_gear import SLOTS as WIRE
from variants import Variant

NATIVE_SLOTS = list(SLOTS)[:17]
CONDITIONAL = ("itemEffects","setName","setId","procRate","mobTypes","creatureFamilies",
               "spellSchool","pseudoStats","areaTypes","weaponSkills","randomSuffixOptions")


@contextmanager
def combat_data(bundle,engine,catalog,ids):
    # The bundled Classic item list predates Forever. Replace candidate rows
    # completely so that no legacy stats, sets or proc text survive.
    if (bundle/"FOREVERSIMS-REVISION").read_text().strip()!=FOREVERSIMS:
        raise ValueError("Unexpected ForeverSims revision")
    source = bundle/"data"
    document = json.loads((source/"items.json").read_bytes())
    document["items"] = [row for row in document["items"] if row["id"] not in ids]
    for ident in sorted(ids):
        item = catalog.items[ident]
        kind = item["type"]
        if not 1<=kind<=12 or any(item.get(k) for k in CONDITIONAL):
            raise ValueError("This drop requires a full effect model")
        slots = {11:["finger1","finger2"],12:["trinket1","trinket2"]}.get(kind,[NATIVE_SLOTS[kind-1]])
        stats = market_components(catalog.raw_stats(Variant(ident)),engine)
        document["items"].append(dict(id=ident,name=item["name"],equipSlots=slots,stats=stats,effects=[],
            slot={11:"Finger",12:"Trinket"}.get(kind,slots[0].title())))
    with TemporaryDirectory() as working:
        folder = Path(working)
        for file in source.glob("*.json"):
            if file.name!="items.json":
                (folder/file.name).symlink_to(file.resolve())
        (folder/"items.json").write_text(json.dumps(document,separators=(",",":")))
        yield folder


def compare(bundle,spec,player,book,swaps,iterations=750,seed=3241701,empty=False,verify=False):
    engine,profile = preset(bundle/"data",spec)
    profile.update(iterations=iterations,seed=seed,duration=120)
    original = equipment(engine,profile)
    ids = set()
    changed = {}
    for swap in swaps:
        slot = WIRE.index(swap["slot"])
        ident = swap["item"].get("id")
        key = NATIVE_SLOTS[slot]
        if (key in changed or not ident or Variant(ident) not in book.drops or
                set(swap["item"])!={"id"} or slot not in player.eligible_slots(player.catalog.items[ident])):
            raise ValueError("Unverified native swap")
        if empty:
            original[key] = 0
        changed[key] = ident
        ids.add(ident)
    if not ids or ids.intersection(original.values()) or not EquipLimits(player.catalog.items).valid(original|changed):
        raise ValueError("Incompatible native control")
    control = with_gear(engine,profile,original)
    trial = with_gear(engine,profile,original|changed)
    with combat_data(bundle,engine,player.catalog,ids) as data, Scorer(bundle,data) as scorer:
        before = scorer.score(engine,control)
        after = scorer.score(engine,trial)
        if verify:
            with Scorer(bundle,data) as replay:
                if replay.score(engine,trial)!=after or replay.score(engine,control)!=before:
                    raise ValueError("Native replay mismatch")
    delta = paired(before["scores"],after["scores"],1)
    def limitations(row):
        return dict(effects=row.get("unresolved"),sets=row.get("unresolvedSets"),stats=row.get("unmodeledStats"))
    return dict(engine="ForeverSims",revision=FOREVERSIMS,preset=spec,iterations=iterations,seed=seed,
                duration=120,baseline=statistics.mean(before["scores"]),dps=statistics.mean(after["scores"]),
                gain=delta["dpsPerUnit"],standardError=delta["standardError"],changes=changed,
                controlLimitations=limitations(before),trialLimitations=limitations(after))


if __name__=="__main__":
    import argparse
    from auctions import Buyouts
    from market_jobs import demos
    from loot_sources import add_drops
    from player_gear import PlayerGear
    from variants import MarketCatalog
    parser = argparse.ArgumentParser()
    for flag in ("bundle","database","report"):
        parser.add_argument("--"+flag,type=Path,required=True)
    args = parser.parse_args()
    catalog = MarketCatalog.load(args.database)
    book = Buyouts([])
    add_drops(book,["blackrock-depths","scholomance"])
    rows = []
    for spec,request in demos().items():
        player = PlayerGear(request,catalog)
        ident = 11933 if spec.split("-")[0] in ("warrior","rogue","hunter","paladin") else 18691
        swaps = [dict(slot="Neck",item=dict(id=ident))]
        for empty in (False,True):
            result = compare(args.bundle,spec,player,book,swaps,empty=empty,verify=True)
            rows.append(dict(result,neckRemovedForControl=empty,source=book.drops[Variant(ident)]))
            print(spec,empty,result["gain"],flush=True)
    if len(rows)!=18:
        raise ValueError("Missing classes")
    args.report.write_text(json.dumps(rows,indent=2)+"\n")
