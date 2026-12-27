// M94 offline controls, independent of the M90 timing and search.
import assert from "node:assert/strict";
import { createHash, hash } from "node:crypto";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { auctionEnhancementCatalogInfo as catalog, resolveExactEnhancements } from "../lib/wow/auctionEnhancementCatalog.ts";
import { budget, slotName } from "./replay-auction-fury81.mjs";
import { quote, region } from "./replay-auction-fury90-gems.mjs";
import { receiptChecker } from "./replay-auction-receipt.mjs";
import { load } from "./select-auction-fury90.mjs";
import { checker } from "./verify-auction-fury90.mjs";

const jewelry = ["NECK", "FINGER_1", "FINGER_2"];

export function hostChoices(slot, p) {
  if (!jewelry.includes(slot)) return { gap: "otherSlot" };
  if (!p.gildra_no_item_effects || p.set_id) return { gap: "effects" };
  if (p.socket_bonus_id || !["0,0,0", "7,0,0"].includes(p.socket_colors.join())) return { gap: "socketRules" };
  const r = resolveExactEnhancements({
    itemId: p.id, inventoryType: p.inventory_type, itemClassId: p.item_class,
    itemSubclassId: p.item_subclass, itemLevel: p.ilevel,
    socketColors: p.socket_colors.map((c) => c === 7 ? 14 : 0),
    build: catalog.build, revision: catalog.simcRevision, engine: "SimulationCraft", hasOnUseEffect: false,
  }, { level: 90, faction: "HORDE" });
  if (!r.verified) return { gap: r.reason };
  return { [slotName(slot)]: {
    gem: r.gemChoices[0] ?? [], enchant: r.enchantChoices, gaps: r.coverageGaps ?? [],
  } };
}

export function resolveHost(slot, p, prices) {
  const options = hostChoices(slot, p);
  return options.gap ? options : region(options, prices);
}

// Picks must reference the host-specific catalog built in this market.
// The archived Slayer has no installed gems or category-limited enchants.
export function bill(parts, prices, cap = budget) {
  const quantities = new Map(), categories = new Set(), slots = new Set(), auctions = new Set();
  let cost = 0;
  for (const { slot, auction, price, host, enhancements } of parts) {
    if (slots.has(slot) || auctions.has(auction) || !Number.isSafeInteger(price) || price <= 0) return null;
    slots.add(slot);
    auctions.add(auction);
    cost += price;
    const kinds = new Set();
    for (const e of enhancements) {
      if (!host.entries.includes(e) || !e.slots.includes(slotName(slot)) || kinds.has(e.kind)) return null;
      kinds.add(e.kind);
      if (e.category && categories.has(e.category)) return null;
      if (e.category) categories.add(e.category);
      const entry = quantities.get(e.item) ?? { itemId: e.item, kind: e.kind, quantity: 0 };
      if (entry.kind !== e.kind) return null;
      entry.quantity++;
      quantities.set(e.item, entry);
    }
  }
  let total = cost;
  const consumables = [...quantities.values()];
  for (const c of consumables) {
    c.quotedCopper = quote(prices, c.itemId, c.quantity);
    if (!(c.quotedCopper > 0)) return null;
    total += c.quotedCopper;
  }
  return consumables.length && total <= cap ? { cost, total, consumables } : null;
}

function controls(pool, prices) {
  const modes = new Map();
  // Deterministic witnesses, not a DPS ordering.
  pool.sort((a,b) => b.level - a.level || a.price - b.price || a.auction - b.auction);
  for (const p of pool) {
    const gem = p.gems[0], enchant = p.enchants[0];
    const one = (mode, enhancements) => {
      const parts = [{ ...p, enhancements }];
      if (!modes.has(mode) && bill(parts, prices)) modes.set(mode, parts);
    };
    if (gem && p.slot === "NECK") one("neckGem", [gem]);
    if (enchant) one("ringEnchant", [enchant]);
    if (gem && enchant) one("ringBoth", [gem, enchant]);
  }
  // Two distinct variants avoid reusing one lot in interchangeable slots.
  const second = pool.filter(p => p.slot === "FINGER_2" && p.enchants.length && !p.limited);
  twoRings: for (const a of pool.filter(p => p.slot === "FINGER_1" && p.enchants.length && !p.limited)) {
    for (const b of second) {
      if (a.auction === b.auction || a.price + b.price >= budget) continue;
      for (const x of a.enchants) {
        const y = b.enchants.find(e => e.id === x.id && e.item === x.item);
        if (!y) continue;
        const parts = [{ ...a, enhancements: [x] }, { ...b, enhancements: [y] }];
        if (!bill(parts, prices)) continue;
        modes.set("twoRings", parts);
        break twoRings;
      }
    }
  }
  // Exercise aggregated regional stock across distinct realm lots. Prefer a
  // real price step over two units at the cheapest tier when one is available.
  const rings = pool.filter(p => p.slot === "FINGER_1" && p.gems.length);
  for (const a of pool.filter(p => p.slot === "NECK" && p.gems.length)) {
    for (const b of rings) {
      if (a.price + b.price >= budget) continue;
      for (const x of a.gems) {
        if (x.category || !x.units[1] || x.units[1] + a.price + b.price > budget) continue;
        const stepped = x.units[1] !== 2 * x.units[0];
        if (!stepped && modes.has("pair")) continue;
        const y = b.gems.find(g => g.id === x.id && g.item === x.item && !g.category);
        if (!y) continue;
        const parts = [{ ...a, enhancements: [x] }, { ...b, enhancements: [y] }];
        if (!bill(parts, prices)) continue;
        modes.set("pair", parts);
        if (stepped) return modes;
      }
    }
  }
  return modes;
}

export function evidence(row, source, metadata) {
  const { snapshot, realm } = row, { prices } = source;
  const gear = checker(row, source, prices), receipt = receiptChecker(source.offers, prices);
  const pool = [], gaps = {}, cache = new Map();
  const coverage = { slots: 0, staticHosts: 0, catalogGaps: 0, omittedChoices: 0, singles: 0, both: 0 };
  for (const c of row.candidates) for (const slot of c.slots) {
    coverage.slots++;
    const p = metadata.get(JSON.stringify(c.change));
    assert.equal(p.id, c.change.itemId);
    assert.equal(p.ilevel, c.level);
    const tag = JSON.stringify([slot,p.id,p.inventory_type,p.item_class,p.item_subclass,p.ilevel,
      p.gildra_no_item_effects,p.set_id,p.socket_bonus_id,p.socket_colors]);
    if (!cache.has(tag)) cache.set(tag, resolveHost(slot, p, prices));
    const host = cache.get(tag);
    if (host.gap) {
      gaps[host.gap] = (gaps[host.gap] ?? 0) + 1;
      continue;
    }
    coverage.staticHosts++;
    if (host.coverage.some(c => c.gaps)) coverage.catalogGaps++;
    for (const g of host.coverage) coverage.omittedChoices += g.affordable - g.selected;
    const [auction, price] = c.lots[0];
    const entries = host.entries.filter(e => e.units[0] > 0 && e.units[0] + price <= budget)
      .sort((a,b) => a.units[0] - b.units[0] || a.id - b.id);
    const gems = entries.filter(e => e.kind === "gem"), enchants = entries.filter(e => e.kind === "enchant");
    coverage.singles += entries.length;
    for (const g of gems) for (const e of enchants) {
      if (g.units[0] + e.units[0] + price <= budget) coverage.both++;
    }
    if (entries.length) pool.push({ slot, auction, price, host, gems, enchants,
      limited: Boolean(c.equip.limitCategoryId || c.equip.uniqueEquipped),
      key: c.key, change: c.change, level: c.level });
  }
  const checked = [];
  for (const [mode, parts] of controls(pool, prices)) {
    const { cost, total, consumables } = bill(parts, prices);
    const verified = gear({ snapshot, realm, cost, parts: parts.map(p => [p.slot,p.key,p.auction,p.price]) });
    assert.deepEqual([...verified.lost,...verified.gained,...verified.unverifiedSets], []);
    const purchases = parts.map(p => ({ slotType: p.slot, variantKey: p.key, auctionId: p.auction,
      lotCostCopper: p.price, itemId: p.change.itemId, quantity: 1 }));
    const result = { purchases, itemsCopper: cost, totalCopper: total, enhancement: { configuration: { consumables } } };
    assert.ok(receipt({ result, budgetCopper: budget }).exact);
    checked.push({ mode, cost, total, consumables,
      parts: parts.map(({ slot, auction, price, key, change, level, enhancements }) =>
        ({ slot, auction, price, key, change, level, enhancements })) });
  }
  return { snapshot, realm, coverage, gaps, controls: checked };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const folder = process.argv[2];
  const raw = readFileSync(join(folder,"metadata.jsonl"));
  assert.equal(hash("sha256",raw),"43954507740a7f20eef7ed1747564b6a114447bdde550c5598f667ebf9bcb831");
  const metadata = new Map(raw.toString().trim().split("\n").map(line => {
    const { change, item } = JSON.parse(line);
    return [JSON.stringify(change), item];
  }));
  const rows = [], intake = createHash("sha256");
  for (const { row, source } of load(folder)) {
    intake.update(JSON.stringify(row) + "\n");
    rows.push(evidence(row, source, metadata));
  }
  assert.equal(intake.digest("hex"),"47160373f5d671f630ba07d1def9b30e85ffe17e1298336a0be012b4e7b37b4b");
  assert.equal(rows.length, 12);
  for (const row of rows) console.log(JSON.stringify(row));
}
