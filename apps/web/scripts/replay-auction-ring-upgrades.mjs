import { hash } from "node:crypto";
import { join } from "node:path";
import { writeFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
import assert from "node:assert/strict";
import { readMarket, archive } from "./replay-auction-region.mjs";
import { auditRings, counts } from "./replay-auction-necklaces.mjs";
import { ringReceipts } from "./replay-auction-rings.mjs";
import { receiptChecker } from "./replay-auction-receipt.mjs";
import { auctionGearPurchase } from "../lib/wow/auctionGearPlanner.ts";
import { exactCommodityQuote } from "../lib/wow/auctionGearCost.ts";
import {
  auctionEnhancementCatalogInfo as catalog,
  resolveExactEnhancements,
} from "../lib/wow/auctionEnhancementCatalog.ts";

function choices(o) {
  if (!o) return [null];
  const candidate = o.candidate,
    v = candidate.variants[0],
    resolution = v.resolution;
  const target = {
    ...candidate,
    itemLevel: v.itemLevel,
    socketColors: resolution.enhancements.socketColors,
    build: catalog.build,
    revision: catalog.simcRevision,
    engine: resolution.engine,
    hasOnUseEffect: false,
  };
  const result = resolveExactEnhancements(target, { level: 90, faction: "ALLIANCE" });
  assert.ok(result.verified);
  const usable = (x) => !x.uniqueEquipped && !x.category && !x.profession;
  const gems = (result.gemChoices[0] ?? []).filter((x) => x.consumableItemId === 115803 && usable(x));
  const enchants = result.enchantChoices.filter((x) => [172359, 244010].includes(x.consumableItemId) && usable(x));
  const choices = [];
  for (const gem of [null, ...gems])
    for (const enchant of [null, ...enchants]) {
      choices.push({
        variant: o.variantKey,
        gem: gem?.simulationId ?? 0,
        enchant: enchant?.simulationId ?? 0,
        items: [gem, enchant].filter(Boolean).map((x) => [x.kind, x.consumableItemId]),
      });
    }
  return choices;
}

export function quoteUpgrades(prices, hosts) {
  const totals = new Map();
  for (const x of hosts)
    for (const [kind, id] of x?.items ?? []) {
      const item = totals.get(id) ?? { kind, itemId: id, quantity: 0 };
      assert.equal(kind, item.kind);
      item.quantity++;
      totals.set(id, item);
    }
  const consumables = [];
  for (const item of totals.values()) {
    const quote = exactCommodityQuote(prices[item.itemId]?.ladder ?? [], item.quantity);
    if (quote.missingQuantity || quote.totalCopper === null) return null;
    consumables.push({ ...item, quotedCopper: quote.totalCopper, levels: quote.levels, missingQuantity: 0 });
  }
  return consumables;
}
export function upgradePlan(region, spec, dir = archive) {
  const model = auditRings(region, dir, dir, spec);
  const cases = new Map([["+", [null, null]]]);
  const markets = [];
  for (const [realm, market] of region.realms) {
    const base = ringReceipts(region, model, realm, 100, spec, []);
    const options = new Map(base.offers.map((o) => [o.auctionId, o]));
    const check = receiptChecker(market.offers, region.prices);
    const rows = [];
    for (const row of base.rows) {
      let i = 0;
      const picks = row.keys.map((k, j) => {
        if (!k) return null;
        const o = options.get(row.auctions[i++]);
        assert.equal(o.variantKey, k);
        return { ...o, candidate: { ...o.candidate, slotType: "FINGER_" + (j + 1) } };
      });
      const purchases = picks.filter(Boolean).map(auctionGearPurchase);
      const [left, right] = picks.map(choices);
      for (const a of left)
        for (const b of right) {
          const hosts = [a, b],
            consumables = quoteUpgrades(region.prices, hosts);
          if (!consumables) continue;
          const totalCopper = row.cost + consumables.reduce((n, x) => n + x.quotedCopper, 0);
          if (totalCopper > 1000000) continue;
          const result = {
            purchases,
            itemsCopper: row.cost,
            totalCopper,
            enhancement: { configuration: { consumables } },
          };
          assert.ok(check({ budgetCopper: totalCopper, result }).exact);
          assert.throws(() => check({ budgetCopper: totalCopper - 1, result }), /invalid_receipt/);
          const key = hosts.map((h) => (h ? [h.variant, h.gem, h.enchant].join("/") : "")).join("+");
          if (cases.has(key)) assert.deepEqual(cases.get(key), hosts);
          cases.set(key, hosts);
          const selected = picks.filter(Boolean);
          const optionIds = selected.map((o) => [o.auctionId, o.candidate.slotType, o.variantKey].join(":"));
          const slots = hosts.flatMap((h, j) =>
            h
              ? [
                  {
                    slotType: picks[j].candidate.slotType,
                    variantKey: h.variant,
                    enchantId: h.enchant,
                    gemIds: Array(picks[j].candidate.variants[0].resolution.enhancements.socketCount).fill(h.gem),
                  },
                ]
              : [],
          );
          const configuration = { key, status: "priced", itemsCopper: row.cost, totalCopper, slots, consumables };
          rows.push({ key, cost: totalCopper, auctions: row.auctions, optionIds, configuration });
        }
    }
    markets.push({ realm, rows, offers: base.offers });
  }
  const keys = new Set(
    [...cases.values()]
      .flat()
      .filter(Boolean)
      .map((h) => h.variant),
  );
  const variants = model.input.variants
    .filter((v) => keys.has(v.key))
    .map((v) => ({ ...v, level: model.variants.get(v.key).itemLevel }));
  const data = { spec, source: model.input.sha256, variants, cases: Object.fromEntries(cases) };
  return { counts: counts(model.lots), markets, input: { ...data, sha256: hash("sha256", JSON.stringify(data)) } };
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const region = readMarket();
  for (const spec of [72, 251]) {
    const { markets, input, counts } = upgradePlan(region, spec);
    console.log(
      spec,
      counts,
      markets.map((m) => [m.realm, m.rows.length]),
      Object.keys(input.cases).length,
    );
    writeFileSync(join(archive, "upgrades-" + spec + ".input.json"), JSON.stringify(input), { mode: 0o600 });
  }
}
