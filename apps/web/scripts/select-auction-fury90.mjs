// Prove intake and metadata for each physical lot. No ilvl or DPS shortlist.
import assert from "node:assert/strict";
import { hash } from "node:crypto";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { input, intake } from "./replay-auction-fury90.mjs";
import { markets } from "./replay-auction-fury81.mjs";
import { variantEntity } from "../lib/wow/auctionGearDiscovery.ts";
import { normalizeGearCandidate } from "../lib/wow/gearCandidates.ts";
import { auctionGearSlots } from "../lib/wow/auctionGearSelection.ts";
import { trialSlots } from "../lib/wow/auctionEquipmentTrial.ts";
import { validateGearLoadout } from "../lib/wow/gearCompatibility.ts";
import limits from "../data/wow/auction-enhancements/equipment-limits.json" with { type: "json" };
import db from "../tests/auction/completion/fixtures/fury90-equipment.json" with { type: "json" };

export function baseGear(owned) {
  const slots = trialSlots(input.classId, input.specId);
  const base = auctionGearSlots.map((slotType) => {
    const [itemId, level] = owned[slotType];
    const [cls, itemSubclassId, inventoryType, uniqueEquipped, setId, limitCategoryId] = db.limits[itemId];
    assert.ok(slots(cls, itemSubclassId, inventoryType).includes(slotType));
    const limitQuantity = limits.quantities[limitCategoryId];
    assert.ok(!limitCategoryId || limitQuantity);
    return { slotType, itemId, level, itemSubclassId, inventoryType, uniqueEquipped, setId, limitCategoryId, limitQuantity };
  });
  assert.equal(base.length, 16);
  validateGearLoadout(base, input.specId);
  return base;
}

export function classifyVariant(row, offer, records, v, link) {
  if (
    !v || v.gildra_metadata_version !== 2 || v.unknown_bonus_count ||
    !v.content_tuning_known || !v.redirected_stats_known ||
    !(v.ilevel >= 1 && v.ilevel <= 1000 && v.required_level >= 0 && v.required_level <= 90)
  ) return "unresolved";
  if (v.required_profession_id) return "professionGap";
  const entity = variantEntity(records.get(offer.itemId), offer, v.required_level, v.ilevel);
  const candidates = row.slots.map((slotType) => normalizeGearCandidate(entity, { ...input, slotType }));
  const c = candidates[0];
  const { itemId, itemSubclassId, inventoryType } = c;
  const { uniqueEquipped, limitCategoryId, limitQuantity, setId = 0 } = c.constraints;
  if (candidates.some((a) =>
    !a.eligible || a.itemId !== v.id || a.itemClassId !== v.item_class ||
    a.itemSubclassId !== v.item_subclass || a.inventoryType !== v.inventory_type ||
    a.constraints.uniqueEquipped !== v.unique_equipped || (a.constraints.setId ?? 0) !== v.set_id ||
    (a.constraints.limitCategoryId && !a.constraints.limitQuantity)
  )) return "metadataGap";
  const { key, change, slots } = row;
  return {
    key, change, slots, level: v.ilevel, lots: [],
    // The Rust join is for static numeric inputs only. Never replay sorted
    // bonus lists on the character or infer effect coverage from this flag.
    m69: link?.[0] ?? false,
    m69SameOrder: link?.[1] ?? false,
    effects: !v.gildra_no_item_effects,
    weaponGap: v.item_class === 2 && !v.gildra_weapon,
    equip: { itemId, itemSubclassId, inventoryType, uniqueEquipped, limitCategoryId, limitQuantity, setId },
  };
}

export function select(source, base, metadata, links, intakeRow = intake(source)) {
  const { snapshot, realm, total, admitted } = intakeRow;
  assert.equal(snapshot, source.snapshot);
  assert.equal(realm, source.realm);
  const counts = { ...intakeRow.counts };
  const offers = new Map(source.offers.map((o) => [o.auctionId, o]));
  assert.equal(offers.size, source.offers.length);
  const groups = new Map();
  for (const row of admitted) {
    const { key, change, lot } = row;
    const offer = offers.get(lot[0]);
    assert.ok(offer && offer.quantity === 1);
    const id = JSON.stringify(change);
    assert.ok(metadata.has(id));
    const value = classifyVariant(row, offer, source.records, metadata.get(id), links[snapshot]?.[key]);
    if (typeof value === "string") {
      counts[value] = (counts[value] ?? 0) + 1;
      continue;
    }
    if (!groups.has(key)) groups.set(key, value);
    const g = groups.get(key);
    assert.deepEqual(g.change, change, "normalized key groups different bonus orders");
    g.lots.push(lot);
  }
  const candidates = [...groups.values()];
  for (const c of candidates) c.lots.sort((a,b) => a[1] - b[1] || a[0] - b[0]);
  counts.eligible = candidates.reduce((n, c) => n + c.lots.length, 0);
  assert.equal(Object.values(counts).reduce((a,b) => a+b, 0), total);
  return { snapshot, realm, total, counts, base, candidates };
}

export function selector(folder) {
  const read = (file, digest) => {
    const bytes = readFileSync(join(folder, file));
    assert.equal(hash("sha256",bytes), digest);
    return bytes.toString("utf8");
  };
  // The M84 static DBC resolver probes effects and unresolved rows in M70.
  // Its link file is owned-only, without the M69 reference lookup.
  const linkData = readFileSync(join(folder,"links.json"));
  const fast = hash("sha256",linkData) === "57ab36c0687e00cb08444584bfe36cfc78a42d339cf0dfeba95f9016036ebece";
  if (!fast) assert.equal(hash("sha256",linkData),"7c109dd9abe0110115b575840870aa98efb44b8b38ca760a3633bc0deb82a719");
  const { links, owned } = JSON.parse(linkData.toString("utf8"));
  const base = baseGear(owned);
  const raw = read("metadata.jsonl",fast
    ? "43954507740a7f20eef7ed1747564b6a114447bdde550c5598f667ebf9bcb831"
    : "892d2fa9bb42e7fa23f6ed556658b2022d8a1f663793eab213dbf18d908eddc8");
  const metadata = new Map(raw.trim().split("\n").map((line) => {
    const { change, item } = JSON.parse(line);
    return [JSON.stringify(change), item];
  }));
  return (source, prepared) => select(source, base, metadata, links, prepared);
}

export function* load(folder) {
  const filter = selector(folder);
  for (const source of markets()) yield { source, row: filter(source) };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href)
  for (const {row} of load(process.argv[2])) console.log(JSON.stringify(row));
