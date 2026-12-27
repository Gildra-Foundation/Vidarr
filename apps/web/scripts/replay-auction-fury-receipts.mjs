// M68. Reconcile M66 combat commands against immutable M49 metadata, M52 gear,
// full realm lots, and regional commodity ladders. Never certifies combat effects.
import assert from "node:assert/strict";
import { createHash, hash } from "node:crypto";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { gunzipSync } from "node:zlib";
import { readMarket } from "./replay-auction-region.mjs";
import { catalogRestrictions, context } from "./replay-auction-necklaces.mjs";
import { receiptChecker } from "./replay-auction-receipt.mjs";
import { variantEntity } from "../lib/wow/auctionGearDiscovery.ts";
import { auctionGearSlots } from "../lib/wow/auctionGearSelection.ts";
import { auctionVariantKey, resolvedAuctionVariant } from "../lib/wow/auctionItemVariant.ts";
import { normalizeGearCandidate } from "../lib/wow/gearCandidates.ts";
import { setState, trialLots, trialSlots } from "../lib/wow/auctionEquipmentTrial.ts";
import { resolveEquipment, validateGearLoadout } from "../lib/wow/gearCompatibility.ts";
import {
  auctionEnhancementCatalogInfo as catalog,
  resolveExactEnhancements,
} from "../lib/wow/auctionEnhancementCatalog.ts";
import limits from "../data/wow/auction-enhancements/equipment-limits.json" with { type: "json" };
import db from "../tests/auction/completion/fixtures/role-equipment-m57.json" with { type: "json" };

export const budgetCopper = 12500000;
const fixtures = "tests/auction/completion/fixtures";
const spec = "fury-warrior";
const specId = 72;
const inputPages = {
  "eu-20261225-0622": "9fb407ce7c818183a10cfeac216f32de5c1b5a1508b6374e0bc5377821942998",
  "us-20261225-0018": "befc27ea6eec774dc17993b6a6d86d8bcc7a2a794f42343795fb3aaa82f5bf2a",
};

function nativeIndex(pages, snapshot) {
  const prefix = join(pages, snapshot + "." + spec);
  const bytes = readFileSync(prefix + ".input.json");
  const source = hash("sha256", bytes);
  const plan = JSON.parse(bytes);
  assert.equal(plan.spec, spec);
  assert.equal(plan.characterLevel, 90);
  const index = new Map(),
    digest = createHash("sha256");
  for (let offset = 0; offset < plan.variants.length; offset += 64) {
    const raw = readFileSync(join(prefix + ".pages", String(offset).padStart(5, "0") + ".json"));
    digest.update(raw);
    const page = JSON.parse(raw);
    assert.equal(page.source, source);
    assert.equal(page.result.variants.length, Math.min(64, plan.variants.length - offset));
    for (const [j, v] of page.result.variants.entries()) {
      const req = plan.variants[offset + j];
      assert.equal(req.key, v.key);
      assert.equal(req.change.itemId, v.itemId);
      assert.ok(!index.has(v.key));
      index.set(v.key, { ...v, change: req.change, engine: page.result.engine });
    }
  }
  assert.equal(digest.digest("hex"), inputPages[snapshot], "unexpected M49 page content");
  return index;
}

function control() {
  const { controls } = JSON.parse(gunzipSync(readFileSync(join(fixtures, "role-market-m41.json.gz"))));
  const actor = controls.find((a) => a.spec === spec);
  assert.deepEqual([actor.classId, actor.id, actor.race], [1, specId, 3]);
  const slots = trialSlots(actor.classId, actor.id);
  const base = actor.equipment.map(({ slot: { type: slotType }, item: { id: itemId } }) => {
    const [cls, itemSubclassId, inventoryType, uniqueEquipped, setId, limitCategoryId] = db.equipped[itemId];
    assert.ok(slots(cls, itemSubclassId, inventoryType).includes(slotType));
    const limitQuantity = limits.quantities[limitCategoryId];
    assert.ok(!limitCategoryId || limitQuantity);
    return { slotType, itemId, itemSubclassId, inventoryType, uniqueEquipped, setId, limitCategoryId, limitQuantity };
  });
  assert.equal(base.length, 16);
  validateGearLoadout(base, specId);
  return base;
}

// Reconstruct the exact arguments used by fury_screen.offers. Modifier types
// 38..51 stay in the physical key and only their bonus IDs enter the SimC line.
function command(slotType, { itemId, contextId, bonusIds, modifiers }, q) {
  const slot = slotType.toLowerCase().replace("finger_", "finger").replace("trinket_", "trinket");
  const mods = new Map(modifiers.map((m) => [m.type, m.value]));
  assert.ok([...mods.keys()].every((k) => [9, 28, 29, 30].includes(k) || (k >= 38 && k <= 51)));
  const fields = [slot + "=" + (slot.startsWith("trinket") ? "" : "gildra_candidate"), "id=" + itemId, "source=local"];
  if (contextId) fields.push("context=" + contextId);
  if (mods.has(9)) fields.push("drop_level=" + mods.get(9));
  if (mods.has(28)) fields.push("content_tuning=" + mods.get(28));
  const stats = [29, 30].filter((k) => mods.has(k)).map((k) => mods.get(k));
  if (stats.length) fields.push("crafted_stats=" + stats.join("/"));
  if (bonusIds.length) fields.push("bonus_id=" + bonusIds.join("/"));
  if (q) fields.push(q.kind + "_id=" + q.simulationId);
  return fields.join(",");
}

export function enhancementOptions(v) {
  const options = resolveExactEnhancements(
    {
      ...v,
      socketColors: v.enhancements.socketColors,
      build: catalog.build,
      revision: catalog.simcRevision,
      hasOnUseEffect: v.nativeNoItemEffects ? false : undefined,
    },
    { level: 90, faction: "ALLIANCE" },
  );
  assert.ok(options.verified, "unknown enhancement metadata");
  return options;
}

function enhancement(q, v, purchase, realm, kind) {
  const { variantKey: key, slotType: slot, auctionId, lotCostCopper: hostPrice } = purchase;
  assert.deepEqual(
    [q.realm, q.key, q.slot, q.auctionId, q.hostPrice, q.kind, q.sockets, q.socket],
    [realm, key, slot, auctionId, hostPrice, kind, v.enhancements.socketCount, kind === "gem" ? 0 : -1],
  );
  const options = enhancementOptions(v);
  const choices = kind === "gem" ? options.gemChoices[q.socket] : options.enchantChoices;
  const choice = choices?.find(
    (c) => c.kind === kind && c.simulationId === q.simulationId && c.consumableItemId === q.itemId,
  );
  // M52 has no installed enhancements. M66 allows just one unrestricted choice.
  assert.ok(choice && !choice.category && !choice.uniqueEquipped && q.restricted === false, "unverified consumable");
  return { kind, itemId: q.itemId, quantity: 1, quotedCopper: q.price };
}

function active(items) {
  const state = setState(items, specId, db.spells);
  assert.equal(state.pending.size, 0);
  return state.active;
}

export function furyReceiptChecker(market, prices, records, native) {
  const base = control(),
    before = active(base);
  const offers = new Map(market.offers.map((o) => [o.auctionId, o]));
  assert.equal(offers.size, market.offers.length);
  const check = receiptChecker(market.offers, prices);
  return ({ realm, commands, parts, kind, cost, consumable: q }) => {
    assert.equal(realm, market.connectedRealmId);
    assert.ok(["single", "pair", "joint", "enchant", "gem"].includes(kind));
    if (kind === "joint") {
      assert.ok(parts.length >= 3 && parts.length <= base.length, "joint requires 3-16 changes");
      assert.ok(q == null, "joint purchases have no consumables");
    } else assert.equal(parts.length, kind === "pair" ? 2 : 1);
    assert.ok(
      parts.every((part) => Array.isArray(part) && part.length === 5),
      "invalid receipt part",
    );
    assert.equal(new Set(parts.map(([slot]) => slot)).size, parts.length, "duplicate slot");
    assert.equal(commands.length, parts.length);
    assert.equal(!!q, kind === "gem" || kind === "enchant");
    const purchases = [],
      consumables = [],
      changes = [],
      levels = [];
    for (const [i, [slotType, variantKey, auctionId, lotCostCopper, itemId]] of parts.entries()) {
      assert.ok(auctionGearSlots.includes(slotType));
      const offer = offers.get(auctionId),
        v = native.get(variantKey);
      assert.ok(offer && v && !v.error, "missing lot or metadata");
      assert.equal(offer.quantity, 1, "M66 expects single-unit lots");
      assert.equal(itemId, offer.itemId);
      assert.equal(auctionVariantKey(offer), variantKey);
      assert.equal(trialLots(v.change, [offer], budgetCopper).lots.length, 1, "wrong variant");
      const variant = resolvedAuctionVariant(offer, v, v.engine);
      assert.ok(!variant.resolution.nativeWeaponMissing);
      assert.equal(variant.resolution.enhancements?.status, "verified");
      assert.equal(v.enhancements.requiredProfessionId, 0);
      const entity = variantEntity(records.get(itemId), offer, v.requiredLevel, v.itemLevel);
      const c = normalizeGearCandidate(entity, { ...context, raceId: 3, slotType });
      assert.ok(c.eligible, c.rejectionReasons.join(","));
      for (const field of ["inventoryType", "itemClassId", "itemSubclassId"]) assert.equal(v[field], c[field]);
      const { uniqueEquipped, setId = 0, limitCategoryId, limitQuantity } = c.constraints;
      assert.equal(uniqueEquipped, v.uniqueEquipped);
      assert.equal(setId, v.setId);
      assert.ok(!limitCategoryId || limitQuantity);
      changes.push({
        slotType,
        itemId,
        inventoryType: v.inventoryType,
        itemSubclassId: v.itemSubclassId,
        uniqueEquipped,
        setId,
        limitCategoryId,
        limitQuantity,
      });
      const purchase = { slotType, variantKey, auctionId, lotCostCopper, itemId, quantity: offer.quantity };
      purchases.push(purchase);
      levels.push(v.itemLevel);
      if (q) consumables.push(enhancement(q, v, purchase, realm, kind));
      assert.equal(command(slotType, v.change, q), commands[i], "wrong simulated change");
    }
    const { final, removesEquipped } = resolveEquipment(base, changes, specId, auctionGearSlots);
    assert.ok(!removesEquipped && final.length === 16 && changes.every((c) => final.includes(c)));
    const after = active(final);
    const result = {
      purchases,
      totalCopper: cost,
      itemsCopper: purchases.reduce((n, x) => n + x.lotCostCopper, 0),
      enhancement: { configuration: { consumables } },
    };
    assert.ok(check({ result, budgetCopper }).exact, "stale price or stock");
    return {
      realm,
      kind,
      cost,
      levels,
      aboveControl: levels.some((l) => l > 344),
      lost: [...before].filter((id) => !after.has(id)),
      gained: [...after].filter((id) => !before.has(id)),
    };
  };
}

export function* furyMarkets(pages) {
  for (const snapshot of Object.keys(inputPages)) {
    const dir = join(fixtures, snapshot);
    const region = readMarket(dir),
      records = catalogRestrictions(region, dir, true);
    const native = nativeIndex(pages, snapshot);
    for (const market of region.realms.values()) {
      yield { snapshot, market, prices: region.prices, records, native };
    }
  }
}

export function replay(pages, folder, inspect) {
  const inputs = ["extra", "upgrades"].flatMap((source, i) => {
    const rows = JSON.parse(readFileSync(join(folder, source + ".json")));
    assert.equal(rows.length, i === 0 ? 649 : 64);
    const purchases = new Set(rows.map((r) => JSON.stringify([r.realm, r.parts, r.commands])));
    assert.equal(purchases.size, rows.length, "duplicate receipt");
    return rows.map((row, index) => ({ source, index, row }));
  });
  const verified = [];
  for (const { snapshot, market, prices, records, native } of furyMarkets(pages)) {
    const realm = market.connectedRealmId;
    const check = furyReceiptChecker(market, prices, records, native);
    const compare = inspect?.({ snapshot, market, prices, records, native });
    for (const { source, index, row } of inputs)
      if (row.realm === realm) {
        try {
          const receipt = { snapshot, source, index, receipt: hash("sha256", JSON.stringify(row)), ...check(row) };
          verified.push(compare ? compare(row, receipt) : receipt);
        } catch (error) {
          throw new Error(source + "[" + index + "] " + error.message, { cause: error });
        }
      }
  }
  assert.equal(verified.length, inputs.length);
  return verified;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const [pages, folder] = process.argv.slice(2);
  assert.ok(pages && folder, "expected M49 catalog, M66 receipts");
  for (const row of replay(pages, folder)) console.log(JSON.stringify(row));
}
