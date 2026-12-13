"""Independent ForeverSims sensitivity check for passive drops on its own presets."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from copy import copy, deepcopy
import json
from pathlib import Path
import statistics
from tempfile import TemporaryDirectory

from auctions import equipment, with_gear, EquipLimits
from calibrate import Scorer, SLOTS, digest, paired, preset
from inventory import FOREVERSIMS
from market_stats import market_components
from native_sets import area_piece, isolated
from mob_placements import creature_type, resolved_stats
from native_mobs import targeted
from native_armor import verified_stats
from native_hands import require_baseline, translate
import native_justice
import native_force
import native_lash
import native_dalrend
import native_justice_swaps
import native_regen
import native_piercing
import native_utility
import native_skills
import native_ironweave
import native_stoneflower
import native_trueaim
import native_stationary
import native_dispels
import native_survival
import native_axes
import native_reactive
import native_shields
import native_violet
import native_quiet
import native_cast_items
import native_skeleton
import native_second_wind
import native_swine
import native_mainhand_events
import native_conditional_events
import native_shots
import native_relics
import native_dire_offhand
from native_hand_controls import bind, checked_row
from player_gear import SLOTS as WIRE, Worn
from variants import Variant, MarketCatalog

NATIVE_SLOTS = list(SLOTS)[:17]
CONDITIONAL = ("itemEffects","procRate","mobTypes","creatureFamilies",
               "spellSchool","pseudoStats","areaTypes","weaponSkills","randomSuffixOptions")


def engine_id(engine, ident):
    # The dedicated paladin binary consults a compiled Classic item model
    # before the supplied catalog. Give verified passive rows a separate,
    # reversible internal key. Only real Forever IDs cross the API boundary.
    if engine not in ("spec","paladin") or type(ident) is not int or not 0 < ident < 1_000_000:
        raise ValueError("Invalid native item identity")
    return ident + 90_000_000 if engine == "paladin" else ident


def market_suffix(catalog, change):
    worn = Worn.from_item(change["item"])
    if worn.enchant or worn.proto() != change["item"]:
        raise ValueError("Noncanonical market item")
    if not worn.suffix:
        return None
    payload = {"id": worn.base, "bonus_lists": [worn.suffix]}
    if (change.get("acquisition") != "market" or
            catalog.resolve(payload)[0] != worn.variant or
            catalog.items[worn.base]["type"] != 11):
        raise ValueError("Unverified market ring")
    suffix = catalog.suffixes[worn.suffix]
    points = catalog.items[worn.base]["scalingOptions"]["0"].get("randPropPoints")
    if (set(suffix) != {"id", "name", "stats"} or type(points) is not int or points <= 0
            or not isinstance(suffix["stats"], list) or len(suffix["stats"]) != 39
            or not all(type(v) is int for v in suffix["stats"]) or not any(suffix["stats"])):
        raise ValueError("Unverified market suffix stats")
    return worn.variant


def passive_row(catalog, ident, engine, equipped=None, *, spec=None, slot=None, target=None, suffix=None):
    """Only convert complete, unmodified stat vectors from the pinned database."""
    if suffix is not None:
        if suffix.base != ident or market_suffix(catalog, {"item":suffix.equipment(), "acquisition":"market"}) != suffix:
            raise ValueError("Different market variant")
    elif type(ident) is not int or ident <= 0 or catalog.resolve({"id":ident})[0] != Variant(ident):
        raise ValueError("Unresolved base variant")
    item = catalog.items[ident]
    kind = item["type"]
    if not 1 <= kind <= 12:
        raise ValueError("Weapon or ranged slot")
    conditional = target is not None and item.get("mobTypes")
    area = area_piece(item,engine,spec,slot)
    if any(item.get(k) for k in CONDITIONAL
           if not (k=="randomSuffixOptions" and suffix) and not (k=="mobTypes" and conditional) and not (k=="areaTypes" and area)):
        raise ValueError("Conditional effect or set")
    isolated(catalog,ident,equipped)
    # Some effects are attached to a scaling row rather than the item itself.
    # Dropping them would turn a partial calculation into a purported replay.
    scaling = item["scalingOptions"]["0"]
    allowed = {"stats","ilvl","randPropPoints"}
    if conditional:
        allowed.add("mobTypeStats")
    if set(scaling) - allowed:
        raise ValueError("Extra scaling effects")
    slots = {11:["finger1","finger2"],12:["trinket1","trinket2"]}.get(kind,[NATIVE_SLOTS[kind-1]])
    raw = verified_stats(catalog.raw_stats(suffix or Variant(ident)),engine,spec,ident,slot)
    if conditional:
        raw = resolved_stats(item,raw,engine,spec,slot,target)
    stats = market_components(raw,engine)
    if not stats:
        raise ValueError("Missing passive stats")
    return dict(id=engine_id(engine,ident),name=catalog.name(suffix) if suffix else item["name"],equipSlots=slots,stats=stats,effects=[],
                slot={3:"Shoulder",11:"Finger",12:"Trinket"}.get(kind,slots[0].title()))


@contextmanager
def combat_data(bundle,engine,catalog,ids,loadouts=None,*,placement=None,target=None):
    spec,slot = placement or (None,None)
    rows = [passive_row(catalog,ident,engine,(loadouts or {}).get(ident),spec=spec,slot=slot,target=target)
            for ident in sorted(ids)]
    with catalog_data(bundle,engine,ids,rows) as data:
        yield data


@contextmanager
def catalog_data(bundle,engine,ids,rows):
    # The bundled Classic item list predates Forever. Replace candidate rows
    # completely so that no legacy stats, sets or proc text survive.
    if (bundle/"FOREVERSIMS-REVISION").read_text().strip()!=FOREVERSIMS:
        raise ValueError("Unexpected ForeverSims revision")
    source = bundle/"data"
    keys = {engine_id(engine,ident) for ident in ids}
    extra = json.loads((source/"engine-items-extra.json").read_bytes())["items"]
    if any(row["id"] in keys for row in extra):
        raise ValueError("Conflicting engine item override")
    document = json.loads((source/"items.json").read_bytes())
    if (keys - ids).intersection(row["id"] for row in document["items"]):
        raise ValueError("Native key collision")
    document["items"] = [row for row in document["items"] if row["id"] not in keys]
    if len(rows)!=len(keys) or {r["id"] for r in rows}!=keys:
        raise ValueError("Unexpected native item rows")
    document["items"].extend(rows)
    with TemporaryDirectory() as working:
        folder = Path(working)
        for file in source.glob("*.json"):
            if file.name!="items.json":
                (folder/file.name).symlink_to(file.resolve())
        (folder/"items.json").write_text(json.dumps(document,separators=(",",":")))
        yield folder


def verified_swaps(player,book,winner,budget,slots):
    """Rebuild the equipped set and receipt before replaying either goal."""
    from loot_sources import changes_for
    gear = list(player.original)
    seen = set()
    swaps = winner["changes"]
    # Rebuild stock from the same validated import as the primary search.
    # The caller may have already credited it, so never increment its counter.
    inventory = Counter(Worn.from_item(x) for x in getattr(book, "inventory", ()))
    player = copy(player)
    player.owned = Counter(x for x in player.original if x.base) + inventory
    for change in swaps:
        slot = WIRE.index(change["slot"])
        worn = Worn.from_item(change["item"])
        if (slot in seen or slots is not None and slot not in slots or not worn.base or
                worn.enchant or worn.proto()!=change["item"] or
                change["oldItem"]!=gear[slot].proto() or worn.base not in player.catalog.items or
                slot not in player.eligible_slots(player.catalog.items[worn.base]) or
                change["acquisition"] not in ("market","loot","owned") or
                (change["acquisition"] == "owned" and not inventory[worn])):
            raise ValueError("Unverified source or slot")
        market_suffix(player.catalog,change)
        seen.add(slot)
        gear[slot] = worn
    if not seen or not player.valid(gear) or changes_for(player,gear,book)!=swaps:
        raise ValueError("Different equipped set or source")
    receipt = player.receipt(gear,book,budget)
    if not receipt or receipt!=(winner["copper"],tuple(winner["lots"])):
        raise ValueError("Different buyouts")
    lots = set(receipt[1])
    purchases = [dict(id=lot.id,name=player.catalog.name(v),copper=lot.copper,quantity=lot.quantity)
                 for v in sorted({w.variant for w in gear if w.base})
                 for lot in book.by_item.get(v,()) if lot.id in lots]
    if (len(lots)!=len(receipt[1]) or purchases!=winner["purchases"] or
            sum(lot["copper"] for lot in purchases)!=winner["copper"]):
        raise ValueError("Different purchase details")
    return swaps


def preset_can_acquire(profile, item, sources):
    from loot_sources import locations
    # A primary route may be inaccessible to the independent preset.
    faction = {"Dwarf":1,"Human":1,"Night Elf":1,"Orc":2}.get(profile["race"])
    if not faction or item.get("factionRestriction",0) not in (0,faction):
        return False
    if not sources:
        return True
    side = "alliance" if faction==1 else "horde"
    return any(d["id"]==item["id"] and d["npcId"]==src["npcId"] and side not in d.get("friendly",[])
               for src in sources for d in locations()[src["location"]]["drops"])


def validate_set_change(catalog, before, changes):
    # The primary player and the native preset can have different companions.
    # Check every changed slot against the full before and after states,
    # including two simultaneous acquisitions or a lost set bonus.
    after = before | changes
    for slot,ident in changes.items():
        if before.get(slot):
            isolated(catalog,before[slot],before.values())
        isolated(catalog,ident,after.values())
    return after


def equipped_use_item(swaps):
    for change in swaps:
        old = change["oldItem"]
        if old.get("id") in native_cast_items.NO_USE:
            if len(swaps)!=1 or set(old)!={"id"} or change["item"].get("id")==old["id"]:
                raise ValueError("Unverified on-use replacement")
            return old["id"]
    return None


def compare(bundle,spec,player,book,swaps,iterations=750,seed=3241701,empty=False,verify=False,
            *,winner=None,budget=0,slots=None):
    if winner is not None:
        if swaps!=verified_swaps(player,book,winner,budget,slots):
            raise ValueError("Winner does not match swaps")
    engine,profile = preset(bundle/"data",spec)
    profile.update(iterations=iterations,seed=seed,duration=120)
    original = equipment(engine,profile)
    # HP5 has a separate, single-placement table, including the final three slots.
    candidate = swaps[0]["item"].get("id") if len(swaps)==1 else None
    regen = player.catalog.items.get(candidate,{}).get("scalingOptions",{}).get("0",{}).get("hp5")
    piercing = player.catalog.items.get(candidate,{}).get("scalingOptions",{}).get("0",{}).get(
        "stats",{}).get(str(native_piercing.STAT))
    # For verified inactive on-use pieces, never compare the incoming
    # item's stats against a different, stronger item from the preset.
    equipped_use = equipped_use_item(swaps) if winner is not None else None
    hand_table = None
    projection = (native_skeleton if candidate==native_skeleton.ITEM and spec==native_skeleton.SPEC else
                  native_cast_items if candidate in native_cast_items.RECORDS else
                  native_quiet if candidate in native_quiet.ITEMS else
                  native_violet if candidate in native_violet.SPELLS else
                  native_shields if candidate in native_shields.RECORDS else
                  native_force if candidate==native_force.ITEM else
                  native_lash if candidate==native_lash.ITEM else
                  native_axes if native_axes.applies(spec,candidate) else
                  native_trueaim if candidate==native_trueaim.ITEM else
                  native_mainhand_events if candidate in native_mainhand_events.ITEMS else
                  native_conditional_events if candidate in (
                      native_conditional_events.ITEMS + native_conditional_events.ADDITIONAL +
                      native_conditional_events.OFF_HAND + tuple(native_conditional_events.RESOURCE)) else
                  native_relics if candidate in native_relics.ITEMS else
                  native_shots if candidate in native_shots.ITEMS else
                  native_swine if candidate==native_swine.ITEM else
                  native_second_wind if candidate==native_second_wind.ITEM else
                  native_reactive if candidate in native_reactive.ITEMS else
                  native_survival if candidate in native_survival.HASHES else
                  native_dispels if candidate in native_dispels.HASHES else
                  native_stationary if candidate in native_stationary.EFFECTS else
                  native_stoneflower if candidate==native_stoneflower.ITEM else
                  native_skills if candidate in native_skills.ITEMS else
                  native_ironweave if candidate in native_ironweave.ITEMS else None)
    if projection in (native_shields,native_violet):
        spec,profile,original = projection.bind(spec,engine,profile,original,player,book,swaps[0])
    utility = candidate in native_utility.SPELLS
    dalrend = any(s["item"].get("id") in native_dalrend.PARTS.values() for s in swaps)
    dire = (spec==native_dire_offhand.SPEC and engine=="spec" and candidate in (18392,18463,18310)
            and swaps[0]["slot"]=="OffHand")
    if not regen and not piercing and not utility and not projection and not dalrend and not dire:
        spec,profile,original,hand_table = bind(spec,engine,profile,original,player,book,swaps)
    ids = set()
    changed = {}
    suffixes = {}
    for swap in swaps:
        slot = WIRE.index(swap["slot"])
        ident = swap["item"].get("id")
        key = NATIVE_SLOTS[slot]
        if projection is native_relics:
            native_relics.validate(bundle,player,original,slot)
            key = "relic"
            original[key] = 0
        variant = market_suffix(player.catalog,swap)
        if variant:
            if winner is None or empty or ident in ids:
                raise ValueError("Expected a unique purchased ring")
            suffixes[ident] = variant
        if (key in changed or not ident or (winner is None and Variant(ident) not in book.drops) or
                (not variant and set(swap["item"])!={"id"}) or slot not in player.eligible_slots(player.catalog.items[ident])):
            raise ValueError("Unverified native swap")
        if not preset_can_acquire(profile,player.catalog.items[ident],book.drops.get(Variant(ident))):
            raise ValueError("Source unavailable to native preset")
        if candidate == native_justice.ITEM:
            if winner is None or empty:
                raise ValueError("Expected verified trinket winner")
            original = native_justice_swaps.starting_gear(spec, original, key, swap, player)
        elif empty or (winner is not None and swap["oldItem"]=={}):
            original[key] = 0
        changed[key] = ident
        ids.add(ident)
    require_baseline(spec,original)
    if (not ids or ids.intersection(original.values()) or
            not all(i in player.catalog.items for i in original.values() if i) or
            not EquipLimits(player.catalog.items).valid(original|changed)):
        raise ValueError("Incompatible native control")
    primary = dict(zip(NATIVE_SLOTS,(i.base for i in player.original),strict=True))
    if dalrend:
        original, set_trial = native_dalrend.transition(player.catalog, spec, primary, original, changed)
        trial_gear = original | changed
    else:
        if projection is native_relics:
            primary["relic"] = primary.pop("ranged")
        validate_set_change(player.catalog,primary,changed)
        trial_gear = validate_set_change(player.catalog,original,changed)
    if native_justice.ITEM in original.values() or native_justice.ITEM in ids:
        native_justice.validate(bundle, player.catalog.items[native_justice.ITEM], player.request["encounter"])
    target = None
    if any(player.catalog.items[i].get("mobTypes") for i in ids):
        target = creature_type(player.request["encounter"])
        if (len(changed)!=1 or target is None or
                any(player.catalog.items[i].get("mobTypes") for i in original.values() if i)):
            raise ValueError("Unverified conditional loadout")
        profile = targeted(profile,engine,target)
    control = with_gear(engine,profile,original)
    translated = {slot:engine_id(engine,ident) for slot,ident in changed.items()}
    trial = with_gear(engine,profile,original|translated)
    # The measured domain covers single swaps only. Never extrapolate it
    # to another loadout by applying multiple conversions in one comparison.
    placement = (spec,next(iter(changed))) if len(changed)==1 else None
    loadouts = {i:trial_gear.values() for i in ids}
    expected_result = None
    projection_result = None
    if suffixes:
        if (equipped_use or projection or dalrend or dire or utility or regen or piercing
                or target is not None or hand_table or candidate==native_justice.ITEM):
            raise ValueError("Unverified market combination")
        rows = [passive_row(player.catalog,i,engine,loadouts[i],suffix=suffixes.get(i))
                for i in sorted(ids)]
        source = catalog_data(bundle,engine,ids,rows)
    elif equipped_use is not None:
        slot, = changed
        if (slot not in ("head","trinket2") or projection or dalrend or dire or utility
                or regen or piercing or target is not None or hand_table or candidate==native_justice.ITEM):
            raise ValueError("Unverified on-use combination")
        native_reactive.validate_request(player.request)
        native_cast_items.validate_rotation(equipped_use,player.player)
        prior = validate_set_change(player.catalog,original,{slot:equipped_use})
        control = with_gear(engine,profile,prior)
        previous_row, prior_digest = native_cast_items.checked_row(
            player.catalog,spec,engine,prior,slot,control,player.request["encounter"])
        next_row = passive_row(player.catalog,candidate,engine,trial_gear.values(),spec=spec,slot=slot)
        source = catalog_data(bundle,engine,ids|{equipped_use},[previous_row,next_row])
    elif dalrend:
        source = native_dalrend.prepare(bundle, player.catalog, engine, control, trial, set_trial)
    elif candidate == native_justice.ITEM:
        slot, = changed
        source, control, trial, expected_pair = native_justice_swaps.prepare(
            bundle, spec, engine, profile, original, slot, player.catalog)
    elif dire:
        if regen or piercing or translated["off_hand"]!=candidate:
            raise ValueError("Unexpected hunter combination")
        row, expected_pair = native_dire_offhand.checked_row(
            player.catalog,candidate,target,trial_gear,control,trial,player.request["encounter"])
        source = catalog_data(bundle,engine,ids,[row])
    elif projection:
        if ((regen and projection not in (native_stoneflower,native_survival)) or piercing or
                (target is not None and projection not in (native_conditional_events,native_quiet,native_cast_items))):
            raise ValueError("Unverified single-item combination")
        slot, = changed
        if projection is native_skeleton:
            native_skeleton.validate(bundle,original,player.player)
            native_reactive.validate_request(player.request)
        if projection is native_cast_items:
            native_cast_items.validate(bundle,candidate,original)
            native_cast_items.validate_rotation(candidate,player.player)
            native_cast_items.validate_pet(candidate,player.player)
            native_reactive.validate_request(player.request)
        if projection is native_force:
            native_force.validate(bundle,original)
            native_reactive.validate_request(player.request)
        if projection is native_lash:
            native_lash.validate(bundle)
            native_reactive.validate_request(player.request)
        if projection is native_axes:
            native_axes.validate(bundle,spec)
        if projection in (native_quiet,native_violet,native_shields,native_reactive,native_dispels,native_axes,native_survival) or (projection is native_conditional_events and
                                             candidate in native_conditional_events.OFF_HAND + tuple(native_conditional_events.RESOURCE)):
            native_reactive.validate_request(player.request)
        if projection is native_swine and spec in ("rogue-combat","warrior-fury") and original["hands"]:
            raise ValueError("Unverified Primal Batskin replacement")
        if projection is native_second_wind:
            native_second_wind.validate(bundle,primary,original,player.catalog)
        # These measurements already include the Hand of Justice fix.
        row, projection_result = projection.checked_row(
            player.catalog,spec,engine,trial_gear,slot,trial,player.request["encounter"])
        source = catalog_data(bundle,engine,ids,[row])
    elif utility:
        if regen or piercing or target is not None:
            raise ValueError("Unverified utility combination")
        slot, = changed
        row, expected_result = native_utility.checked_row(
            player.catalog,spec,engine,trial_gear,slot,trial,player.request["encounter"])
        source = catalog_data(bundle,engine,ids,[row])
    elif piercing:
        if regen or target is not None or native_piercing.total(player.catalog,original)>=6:
            raise ValueError("Unverified piercing baseline")
        native_piercing.validate_target(player.request["encounter"])
        slot, = changed
        row, expected_result = native_piercing.checked_row(player.catalog,spec,trial_gear,slot,trial)
        source = catalog_data(bundle,engine,ids,[row])
    elif regen:
        slot, = changed
        ident, = ids
        item = deepcopy(player.catalog.items[ident])
        expected_row, expected_result = native_regen.check(spec,ident,slot,item,trial)
        item["scalingOptions"]["0"].pop("hp5")
        plain = MarketCatalog([item],[])
        row = (translate(plain,ident,engine,translated[slot]) if NATIVE_SLOTS.index(slot)>=14
               else passive_row(plain,ident,engine,[ident],spec=spec,slot=slot))
        native_regen.verify(row,expected_row)
        source = catalog_data(bundle,engine,ids,[row])
    elif hand_table is not None:
        # These controls already include the corrected Hand of Justice. Pin
        # both profiles here, outside the older passive ranged rebase table.
        if "loksey" in hand_table or "expertise" in hand_table:
            record = hand_table.get("loksey") or hand_table["expertise"]
            if [digest(control),digest(trial)] != [record["control"],record["trial"]]:
                raise ValueError("Different measured hand profiles")
        if "heldTrial" in hand_table and digest(trial) != hand_table["heldTrial"]:
            raise ValueError("Different held item trial")
        expected_result = hand_table.get("rangedResult")
        if "rangedTrial" in hand_table and digest(trial)!=hand_table["rangedTrial"]:
            raise ValueError("Different passive ranged trial")
        slot, = changed
        ident, = ids
        row = checked_row(hand_table,player.catalog,engine,spec,slot,ident,translated[slot],target=target)
        source = catalog_data(bundle,engine,ids,[row])
    else:
        source = combat_data(bundle,engine,player.catalog,ids,loadouts,placement=placement,target=target)
    if expected_result is not None and native_justice.ITEM in trial_gear.values():
        expected_result = native_justice.expected(spec, candidate, slot, trial, expected_result)
    with source as data, Scorer(bundle,data) as scorer:
        # Independent streams keep the secondary check within the same two
        # CPU lanes as the main search, which has already closed by this point.
        with Scorer(bundle,data) as other, ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(other.score,engine,trial)
            before = scorer.score(engine,control)
            after = pending.result()
        if verify:
            with Scorer(bundle,data) as replay:
                if replay.score(engine,trial)!=after or replay.score(engine,control)!=before:
                    raise ValueError("Native replay mismatch")
    if equipped_use is not None and digest(before)!=prior_digest:
        raise ValueError("Changed on-use baseline")
    if dalrend and [digest(before),digest(after)] != [set_trial["before"],set_trial["after"]]:
        raise ValueError("Different set result")
    if dire and (digest(before),digest(after))!=expected_pair:
        raise ValueError("Different hunter results")
    if candidate == native_justice.ITEM and [digest(before), digest(after)] != expected_pair:
        raise ValueError("Different trinket result")
    if projection is native_relics and digest(before["scores"])!=native_relics.measurements()[candidate][3]:
        raise ValueError("Different empty relic scores")
    if projection and digest(after)!=projection_result:
        raise ValueError("Different projected result")
    if piercing and digest(after)!=expected_result:
        raise ValueError("Different piercing result")
    # Held-item results were recorded after the Hand of Justice correction.
    if hand_table and ("loksey" in hand_table or "expertise" in hand_table):
        if [digest(before),digest(after)] != [record["before"],record["after"]]:
            raise ValueError("Different measured hand results")
    if hand_table and "heldResult" in hand_table and digest(after) != hand_table["heldResult"]:
        raise ValueError("Different held item result")
    if hand_table and "rangedResult" in hand_table and digest(after)!=expected_result:
        raise ValueError("Different passive ranged result")
    delta = paired(before["scores"],after["scores"],1)
    def limitations(row):
        return dict(effects=row.get("unresolved"),sets=row.get("unresolvedSets"),stats=row.get("unmodeledStats"))
    context = {}
    if suffixes:
        context["randomSuffixes"] = {key:suffixes[i].suffix for key,i in changed.items() if i in suffixes}
    if equipped_use is not None:
        context.update(equippedItem=equipped_use,onUseExcluded=True,
                       unmodeledUtilitySpells=[e["buffId"] for e in player.catalog.items[equipped_use]["itemEffects"]])
    if projection is native_axes and candidate in native_axes.OTHER:
        if candidate==11702:
            context["unmodeledUtilitySpells"] = [native_axes.OTHER[candidate]]
        else:
            context["noIncomingMelee"] = True
    if projection is native_shots:
        context["noMeleeAttacks" if candidate==native_shots.SABER else "noRangedAttacks"] = True
    if projection is native_conditional_events and candidate in native_conditional_events.SHIELDS:
        context["noIncomingMelee"] = True
    elif projection is native_conditional_events and candidate in native_conditional_events.RESOURCE:
        context["unmodeledUtilitySpells"] = [projection.RESOURCE[candidate]]
        if candidate==273827:
            context["noIncomingMelee"] = True
    elif projection in (native_mainhand_events,native_conditional_events):
        context["noMeleeAttacks"] = True
    elif projection is native_skeleton:
        context["summonedGuardian"] = 11200
    elif projection is native_cast_items:
        if candidate not in native_cast_items.MARKERS:
            context["unmodeledUtilitySpells"] = [e["buffId"] for e in player.catalog.items[candidate]["itemEffects"]]
        if candidate in native_cast_items.NO_USE:
            context["onUseExcluded"] = True
        if candidate in native_cast_items.NO_CAST:
            context["noHarmfulSpellCasts"] = True
        if candidate == 5198:
            context["noRangedAttacks"] = True
        if candidate == 18354:
            context["petFamily"] = "Succubus"
        if candidate == 276743:
            context["noIncomingBleed"] = True
        if candidate in (273041,276743):
            context["noIncomingMelee"] = True
        if candidate in (9449,274159):
            context["noMeleeAttacks"] = True
        if candidate==22268:
            context.update(targetType=target,bonusActive=True)
        if candidate in (273817,280071,274609):
            context.update(targetType=target,bonusActive=False)
    elif projection is native_quiet:
        if candidate in native_quiet.MELEE:
            context["noMeleeAttacks"] = True
        elif candidate in native_quiet.RANGED:
            context["noRangedAttacks"] = True
        else:
            context["noIncomingMelee"] = True
        context["unmodeledUtilitySpells"] = [e["buffId"] for e in player.catalog.items[candidate]["itemEffects"]]
    elif projection is native_violet:
        context["unmodeledUtilitySpells"] = list(native_violet.SPELLS[candidate])
    elif projection is native_shields:
        context["noIncomingMelee"] = True
        context["unmodeledUtilitySpells"] = [native_shields.RECORDS[candidate]["effects"][0]]
    elif projection is native_reactive:
        context["noIncomingMelee"] = True
    if projection is native_relics and candidate!=native_relics.TOTEM:
        context["unmodeledUtilitySpells"] = [player.catalog.items[candidate]["itemEffects"][0]["buffId"]]
    if projection is native_survival:
        context["noIncomingMelee"] = True
        context["unmodeledUtilitySpells"] = list(native_survival.SPELLS[candidate])
    elif projection is native_dispels and candidate in (273293,273839,18370):
        context["noIncomingMelee"] = True
    elif projection is native_dispels and candidate==native_dispels.EYE:
        context["unmodeledUtilitySpells"] = [native_dispels.EYE_SPELL]
    elif projection is native_dispels and candidate in native_dispels.TRINKETS:
        context["unmodeledUtilitySpells"] = list(native_dispels.TRINKETS[candidate])
    elif projection in (native_stationary,native_dispels):
        context["unmodeledUtilitySpells"] = list(projection.EFFECTS[candidate])
    if utility:
        if not dire and digest(after)!=expected_result:
            raise ValueError("Different utility result")
        context["unmodeledUtilitySpell"] = native_utility.SPELLS[candidate]
    if regen:
        if projection not in (native_stoneflower,native_survival):
            native_regen.verify(after,expected_result)
        context["unmodeledHealthPer5"] = regen
    if target is not None and projection not in (native_conditional_events,native_quiet,native_cast_items):
        ident, = ids
        context = dict(targetType=target,bonusActive=target in player.catalog.items[ident]["mobTypes"])
    return dict(**context,engine="ForeverSims",revision=FOREVERSIMS,preset=spec,iterations=iterations,seed=seed,
                duration=120,baseline=statistics.mean(before["scores"]),dps=statistics.mean(after["scores"]),
                gain=delta["dpsPerUnit"],standardError=delta["standardError"],changes=changed,
                controlLimitations=limitations(before),trialLimitations=limitations(after),
                emptySlots=[slot for slot in changed if not original.get(slot)])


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
