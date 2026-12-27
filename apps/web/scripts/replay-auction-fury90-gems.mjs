// M82. Raw regional commodity ladders and actual equipped M70 targets.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { budget, markets } from "./replay-auction-fury81.mjs";
import { receiptChecker } from "./replay-auction-receipt.mjs";
import { exactCommodityCost } from "../lib/wow/auctionGearCost.ts";
import {
  auctionEnhancementCatalogInfo as catalog,
  directRatingHint,
  resolveExactEnhancements,
} from "../lib/wow/auctionEnhancementCatalog.ts";

const hosts = { neck: 273781, finger1: 272150, finger2: 251194 };
const gems = new Map(
  readFileSync("../../standalone/retail-formulas/data/sockets.jsonl", "utf8")
    .trim().split("\n").map((line) => JSON.parse(line)).map((r) => [r.id, r]),
);

export function choices(gear) {
  assert.equal(Object.keys(gear).length, 16);
  assert.equal(catalog.build, "12.1.0.69587");
  assert.ok(catalog.simcRevision.startsWith("18428cd"));
  const slots = {};
  for (const [slot, p] of Object.entries(gear)) {
    assert.deepEqual(p.socket_colors, [hosts[slot] ? 7 : 0, 0, 0]);
    if (hosts[slot]) {
      assert.equal(p.id, hosts[slot]);
      assert.equal(p.socket_bonus_id, 0);
      assert.doesNotMatch(p.encoded_item, /,(gem|enchant)_id=/);
    }
    const result = resolveExactEnhancements({
      itemId: p.id, inventoryType: p.inventory_type, itemClassId: p.item_class,
      itemSubclassId: p.item_subclass, itemLevel: p.ilevel,
      // SimC socket 7 maps to the native prismatic gem mask 14.
      socketColors: p.socket_colors.map((c) => c === 7 ? 14 : 0),
      build: catalog.build, revision: catalog.simcRevision, engine: "SimulationCraft",
      hasOnUseEffect: p.gildra_no_item_effects ? false : undefined,
    }, { level: 90, faction: "HORDE" });
    assert.ok(result.verified, slot);
    slots[slot] = {
      gem: result.gemChoices[0] ?? [],
      enchant: result.enchantChoices,
      gaps: result.coverageGaps ?? [],
    };
  }
  return slots;
}

function candidate(record) {
  const { simulationId: id, consumableItemId: item, category, kind } = record;
  if (record.uniqueEquipped || record.profession || !record.categoryKnown) return;
  const ratings = directRatingHint(kind, id);
  let strength = 0;
  if (kind === "gem") {
    const socket = gems.get(id);
    if (!socket || socket.driver || socket.armor) return;
    strength = socket.primary;
    if (strength) assert.deepEqual(category, { id: 698, limit: 1 });
    else assert.equal(category, undefined);
    if (!strength) assert.deepEqual(ratings, socket.ratings);
    return { kind, id, item, ratings: socket.ratings, strength, category: category?.id ?? 0 };
  }
  if (!category && ratings?.some((x) => x > 0)) return { kind, id, item, ratings, strength, category: 0 };
}

export function quote(prices, item, quantity) {
  const ladder = prices[item]?.ladder ?? [];
  return exactCommodityCost(ladder, quantity);
}

export function region(slots, prices) {
  const entries = new Map(), coverage = [];
  for (const [slot, choices] of Object.entries(slots)) {
    for (const kind of ["gem", "enchant"]) {
      const eligible = choices[kind];
      const quoted = eligible.filter((r) => quote(prices, r.consumableItemId, 1) !== null);
      const affordable = quoted.filter((r) => quote(prices, r.consumableItemId, 1) <= budget);
      let selected = 0;
      if (hosts[slot]) {
        for (const record of affordable) {
          const v = candidate(record);
          if (!v) continue;
          selected++;
          const units = [1, 2, 3].map((n) => quote(prices, v.item, n));
          const key = record.key;
          if (!entries.has(key)) entries.set(key, { ...v, units, slots: [] });
          entries.get(key).slots.push(slot);
        }
      }
      if (eligible.length || (kind === "enchant" && choices.gaps.length)) {
        coverage.push({ slot, kind, eligible: eligible.length, quoted: quoted.length,
          affordable: affordable.length, selected, gaps: choices.gaps.join("/") });
      }
    }
  }
  return { entries: Array.from(entries.values()), coverage };
}

export function verify(goods, prices, receipt) {
  const used = new Set(), counts = new Map(), categories = new Set();
  for (const [slot, kind, id, item] of receipt.parts) {
    const match = goods.entries.find((r) => r.kind === kind && r.id === id && r.item === item);
    assert.ok(match?.slots.includes(slot));
    const key = slot + "/" + kind;
    assert.ok(!used.has(key));
    used.add(key);
    if (match.category) {
      assert.ok(!categories.has(match.category));
      categories.add(match.category);
    }
    counts.set(item, (counts.get(item) ?? 0) + 1);
  }
  const consumables = Array.from(counts, ([itemId, quantity]) => ({
    itemId, quantity, kind: goods.entries.find((g) => g.item === itemId).kind,
    quotedCopper: quote(prices, itemId, quantity),
  }));
  assert.ok(consumables.length > 0 && consumables.every((v) => v.quotedCopper > 0));
  const result = { purchases: [], itemsCopper: 0, totalCopper: receipt.cost,
    enhancement: { configuration: { consumables } } };
  assert.ok(receiptChecker([], prices)({ result, budgetCopper: budget }).exact);
  return consumables;
}

export function regionalCatalog(gear, sources, receipts = []) {
  const slots = choices(gear);
  const regions = new Map();
  let checked = 0;
  for (const { snapshot, realm, prices } of sources) {
    if (!regions.has(snapshot)) regions.set(snapshot, { snapshot, realms: [], budget, ...region(slots, prices) });
    const goods = regions.get(snapshot);
    goods.realms.push(realm);
    for (const row of receipts.filter((r) => r.snapshot === snapshot && r.realm === realm)) {
      verify(goods, prices, row);
      checked++;
    }
  }
  assert.equal(checked, receipts.length);
  return { checked, regions: Array.from(regions.values()) };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const gear = JSON.parse(readFileSync(process.argv[2]));
  const receipts = process.argv[3] ? JSON.parse(readFileSync(process.argv[3])) : [];
  console.log(JSON.stringify(regionalCatalog(gear, markets(), receipts)));
}
