// M66. Emit one assessment per realm. The optional JSONL stream applies *one*
// consumable to the cheapest available copy of a variant in an M57 legal slot.
import assert from "node:assert/strict";
import { hash } from "node:crypto";
import { closeSync, createReadStream, openSync, readFileSync, writeSync } from "node:fs";
import { join } from "node:path";
import { createInterface } from "node:readline";
import { createAuctionGearDiscovery, discoverySlotNormalizer, variantEntity } from "../lib/wow/auctionGearDiscovery.ts";
import { auctionGearSlots } from "../lib/wow/auctionGearSelection.ts";
import { trialLots } from "../lib/wow/auctionEquipmentTrial.ts";
import { exactCommodityQuote } from "../lib/wow/auctionGearCost.ts";
import {
  auctionEnhancementCatalogInfo as catalog,
  resolveExactEnhancements,
} from "../lib/wow/auctionEnhancementCatalog.ts";
import { readMarket } from "./replay-auction-region.mjs";
import { catalogRestrictions, context } from "./replay-auction-necklaces.mjs";

const [pages, trials, output] = process.argv.slice(2);
const budget = 12500000;
const spec = "fury-warrior";
const slots = discoverySlotNormalizer({
  selectedSlots: auctionGearSlots,
  context: (slotType) => ({ ...context, slotType, raceId: 3 }),
});

function metadata(snapshot) {
  const name = snapshot + "." + spec;
  const bytes = readFileSync(join(pages, name + ".input.json"));
  const plan = JSON.parse(bytes);
  const digest = hash("sha256", bytes, "hex");
  assert.equal(plan.spec, spec);
  assert.equal(plan.characterLevel, 90);
  const index = new Map();
  for (let i = 0; i < plan.variants.length; i += 64) {
    const page = JSON.parse(readFileSync(join(pages, name + ".pages", String(i).padStart(5, "0") + ".json")));
    assert.equal(page.source, digest);
    assert.equal(page.build, "80d428d61c4efb7682dcd837cafd98c64f597a20d87bed8d6e2e9ecb75b52392");
    assert.equal(page.result.variants.length, Math.min(64, plan.variants.length - i));
    for (const [j, v] of page.result.variants.entries()) {
      const { key, change } = plan.variants[i + j];
      assert.equal(v.key, key);
      assert.equal(v.itemId, change.itemId);
      assert.ok(!index.has(key));
      index.set(key, { ...v, change, engine: page.result.engine });
    }
  }
  return index;
}

function classify(candidates) {
  if (candidates.some((c) => c.eligible)) return "eligible";
  const relevant = candidates.filter((c) => !c.rejectionReasons.includes("slot_mismatch"));
  const reasons = new Set((relevant.length ? relevant : candidates).flatMap((c) => c.rejectionReasons));
  const pending = candidates.some(
    (c) =>
      c.itemClassId < 0 ||
      c.itemSubclassId < 0 ||
      c.inventoryType < 0 ||
      (c.rejectionReasons.some((r) => r.endsWith("_unverified") || r === "simulation_variant_missing") &&
        !c.rejectionReasons.some((r) => r === "slot_mismatch" || r === "armor_specialization_mismatch")),
  );
  return (pending ? "pending" : "rejected") + "." + [...reasons].sort().join("+");
}

function counter(bucket, reason, n) {
  bucket[reason] = (bucket[reason] ?? 0) + n;
}

function assess(snapshot, market, region, records, native, selected, fd) {
  const realm = market.connectedRealmId;
  const discovery = createAuctionGearDiscovery(market, budget);
  const counts = {
    snapshot,
    realm,
    ...market.intake,
    over_budget: market.offers.length - discovery.affordableLots,
    gear_lots: 0,
    eligible: 0,
    usable: 0,
    variants: 0,
    slot_variants: 0,
    slot_lots: 0,
    exclusions: {},
    gaps: {},
    gem_hosts: 0,
    enchant_hosts: 0,
    gem_choices: 0,
    enchant_choices: 0,
  };
  const items = { gem: new Set(), enchant: new Set() };
  const prices = new Map();
  const foundSlots = new Set();
  for (const id of discovery.unsupportedLotsByItem.keys()) assert.ok(!records.has(id));
  for (const [key, offers] of discovery.offers) {
    const record = records.get(offers[0].itemId);
    if (!record) continue; // M42 independently accounts for the non-equipment remainder.
    const n = offers.length;
    counts.gear_lots += n;
    const reason = classify(slots(variantEntity(record, offers[0])));
    if (reason !== "eligible") {
      counter(counts.exclusions, reason, n);
      continue;
    }
    counts.eligible += n;
    const v = native.get(key);
    const { lots, reordered } = trialLots(v.change, offers, budget);
    assert.equal(reordered, 0);
    if (v.error) {
      counter(counts.exclusions, "native." + v.error, n);
      continue;
    }
    const token = [snapshot, realm, key].join("/");
    const [item, proof, options] = selected.get(token);
    assert.equal(v.itemId, item);
    assert.deepEqual(
      proof,
      lots.map((l) => [l.auctionId, l.buyoutCopper, l.quantity]),
    );
    assert.ok(selected.delete(token));
    const legal = options.map(([slot, remove]) => {
      assert.ok(!remove && auctionGearSlots.includes(slot));
      foundSlots.add(slot);
      return slot;
    });
    assert.ok(legal.length && new Set(legal).size === legal.length);
    counts.usable += n;
    counts.variants++;
    counts.slot_variants += legal.length;
    counts.slot_lots += n * legal.length;
    const result = resolveExactEnhancements(
      {
        ...v,
        socketColors: v.enhancements.socketColors,
        build: catalog.build,
        revision: catalog.simcRevision,
        hasOnUseEffect: v.nativeNoItemEffects ? false : undefined,
      },
      { level: 90, faction: "ALLIANCE" },
    );
    if (!result.verified) {
      counter(counts.gaps, result.reason, 1);
      continue;
    }
    for (const gap of result.coverageGaps ?? []) counter(counts.gaps, gap, 1);
    const seen = new Set();
    const { auctionId, buyoutCopper: hostPrice } = lots[0];
    let lines = "";
    for (const [socket, choices] of [["-1", result.enchantChoices], ...Object.entries(result.gemChoices)]) {
      for (const choice of choices) {
        const { kind, simulationId, consumableItemId: itemId } = choice;
        if (!prices.has(itemId)) {
          const quote = exactCommodityQuote(region.prices[itemId]?.ladder ?? [], 1);
          prices.set(itemId, quote.missingQuantity ? null : quote.totalCopper);
        }
        const price = prices.get(itemId);
        if (price === null || hostPrice + price > budget) continue;
        assert.ok(Number.isSafeInteger(price) && price > 0);
        items[kind].add(itemId);
        seen.add(kind);
        counts[kind + "_choices"] += legal.length;
        if (fd !== null)
          for (const slot of legal)
            lines +=
              JSON.stringify({
                key,
                realm,
                slot,
                kind,
                simulationId,
                itemId,
                price,
                socket: +socket,
                sockets: v.enhancements.socketCount,
                auctionId,
                hostPrice,
                restricted: !!(choice.uniqueEquipped || choice.category),
              }) + "\n";
      }
    }
    if (lines) writeSync(fd, lines);
    for (const kind of seen) counts[kind + "_hosts"]++;
  }
  return { ...counts, slots: foundSlots.size, gem_ids: items.gem.size, enchant_ids: items.enchant.size };
}

const selected = new Map();
for await (const line of createInterface({ input: createReadStream(trials), crlfDelay: Infinity })) {
  if (!line.includes("." + spec)) continue;
  const [name, realm, key, ...row] = JSON.parse(line);
  const [snapshot, actor] = name.split(".");
  assert.equal(actor, spec);
  const token = [snapshot, realm, key].join("/");
  assert.ok(!selected.has(token));
  selected.set(token, row);
}
const fd = output ? openSync(output, "w") : null;
try {
  for (const snapshot of ["eu-20261225-0622", "us-20261225-0018"]) {
    const dir = join("tests/auction/completion/fixtures", snapshot);
    const region = readMarket(dir);
    const records = catalogRestrictions(region, dir, true);
    const native = metadata(snapshot);
    for (const market of region.realms.values())
      console.log(JSON.stringify(assess(snapshot, market, region, records, native, selected, fd)));
  }
  assert.equal(selected.size, 0);
} finally {
  if (fd !== null) closeSync(fd);
}
