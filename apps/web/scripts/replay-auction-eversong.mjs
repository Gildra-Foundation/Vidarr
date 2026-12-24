// Offline replay only. Never pass the archival market to a live purchase API.
import assert from "node:assert/strict";
import { hash } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { join } from "node:path";
import { auctionVariantKey, auctionVariantChange } from "../lib/wow/auctionItemVariant.ts";
import { gearMarketIndex } from "../lib/wow/auctionGearCore.ts";

import { assembleAuctionGear, auctionGearPurchase } from "../lib/wow/auctionGearPlanner.ts";
import { nativeGearSimulationMeasurement, prepareGearChange } from "../lib/wow/gearSimulation.ts";
import { receiptChecker } from "./replay-auction-receipt.mjs";

const archive = new URL("../../../reports/2026-11-16/auction-live-enhanced-performance/", import.meta.url);

const scopes = { finger10000: "finger1", neck10000: "neck", shoulder500: "shoulder", "neck100-v3": "neck" };
export function prepareEversong(name) {
  assert.ok(Object.hasOwn(scopes, name));
  const slot = scopes[name];
  const raw = readFileSync(new URL(`prepared-${name}-lvl90.json`, archive));
  const snapshot = JSON.parse(raw);
  const { market, options, budgetCopper, spec, activeTalentLoadout, equipment, specializations, selectedSlots } =
    snapshot;
  assert.equal(market.connectedRealmId, 1925);
  assert.equal(market.sourceUpdatedAt, "2026-11-18T21:23:38Z");
  assert.equal(spec, "fury-warrior");
  const byID = new Map(market.offers.map((o) => [o.auctionId, o]));
  assert.equal(byID.size, market.offers.length);
  const accepted = new Map();
  for (const o of options) {
    const lot = byID.get(o.auctionId);
    assert.ok(lot && o.candidate.eligible && !accepted.has(o.auctionId));
    assert.equal(o.candidate.slotType, selectedSlots[0]);
    assert.equal(lot.itemId, o.candidate.itemId);
    assert.equal(lot.quantity, o.quantity);
    assert.equal(lot.buyoutCopper, o.costCopper);
    assert.equal(auctionVariantKey(lot), o.variantKey);
    const change = prepareGearChange({
      slotType: selectedSlots[0],
      candidate: o.candidate,
      variantKey: o.variantKey,
      equipment,
      loadout: snapshot.loadout,
    });
    const actual = { contextId: 0, modifiers: [], ...change };
    actual.modifiers.sort((a, b) => a.type - b.type);
    assert.deepEqual(actual, auctionVariantChange(lot, slot));
    accepted.set(o.auctionId, o.candidate.itemLevel);
  }
  const index = gearMarketIndex(market.offers, budgetCopper);
  assert.equal(index[0], market.offers.length);
  const groups = new Map();
  for (const [i, offer] of market.offers.entries()) {
    const key = auctionVariantKey(offer);
    const group = index[1 + i];
    assert.ok(group > 0 && offer.buyoutCopper <= budgetCopper && offer.quantity === 1);
    const item = groups.get(key) ?? {
      key,
      group,
      change: auctionVariantChange(offer, slot),
      level: accepted.get(offer.auctionId) ?? 0,
      lots: [],
    };
    assert.equal(item.group, group);
    assert.equal(item.level, accepted.get(offer.auctionId) ?? 0);
    item.lots.push(offer.auctionId);
    groups.set(key, item);
  }
  assert.equal(new Set([...groups.values()].map((g) => g.group)).size, groups.size);
  // Only export the minimum Armory fields. The source profile is redacted.
  const input = {
    sha256: hash("sha256", raw),
    spec,
    talents: activeTalentLoadout,
    equipment: { equipped_items: equipment.equipped_items },
    specializations: {
      active_specialization: specializations.active_specialization,
      specializations: specializations.specializations,
    },
    variants: [...groups.values()],
  };
  return { input, snapshot };
}

export async function verifyEversong(name, full, bare) {
  return verifyPrepared(name, prepareEversong(name), full, bare);
}

// Controlled comparison of two historical eligibility decisions on the
// very same offers. This never updates production reference trust or stock.
export async function compareNeckCoverage(wide, narrow) {
  const name = "neck10000";
  const a = prepareEversong(name),
    b = prepareEversong("neck100-v3");
  assert.equal(wide.full.sha256, a.input.sha256);
  assert.equal(narrow.full.sha256, b.input.sha256);
  for (const key of ["spec", "talents", "equipment", "specializations"])
    assert.deepEqual(a.input[key], b.input[key]);
  for (const key of ["loadout", "encounter", "selectedSlots", "specId"])
    assert.deepEqual(a.snapshot[key], b.snapshot[key]);
  assert.deepEqual(wide.full.baseline, narrow.full.baseline);
  const full = structuredClone(wide.full),
    bare = structuredClone(wide.bare);
  const lots = new Map(a.snapshot.market.offers.map((o) => [o.auctionId, o]));
  for (const offer of b.snapshot.market.offers) assert.deepEqual(lots.get(offer.auctionId), offer);
  const ids = new Set(a.snapshot.options.map((o) => o.auctionId));
  const added = b.snapshot.options.filter((o) => !ids.has(o.auctionId));
  const variants = new Map(a.input.variants.map((v) => [v.key, v]));
  for (const v of b.input.variants) {
    const original = variants.get(v.key);
    const stored = full.scores[v.key],
      extra = narrow.full.scores[v.key];
    assert.deepEqual(stored.native, extra.native);
    if (!v.level) continue;
    if (original.level) {
      assert.deepEqual(stored, extra);
      continue;
    }
    // Sharing a native key with additional unverified physical offers
    // must not implicitly admit those offers to the comparison.
    assert.deepEqual(original.lots.slice().sort(), v.lots.slice().sort());
    assert.equal(v.lots.length, added.filter((o) => o.variantKey === v.key).length);
    original.level = v.level;
    full.scores[v.key] = extra;
  }
  a.snapshot.options.push(...added);
  for (const precision of Object.keys(bare.results)) {
    const sources = narrow.bare.results[precision];
    for (const [key, value] of Object.entries(sources)) {
      const previous = bare.results[precision][key];
      if (previous) assert.deepEqual(previous, value);
      else bare.results[precision][key] = value;
    }
  }
  return verifyPrepared(name, a, full, bare);
}

async function verifyPrepared(name, { input, snapshot }, full, bare) {
  const { options, market, loadout, budgetCopper, specId, selectedSlots } = snapshot;
  for (const data of [full, bare]) assert.equal(data.sha256, input.sha256);
  const variants = input.variants.filter((v) => v.level > 0);
  const offers = market.offers;
  const checkReceipt = receiptChecker(offers, {});
  function verifyBill(purchases, itemsCopper) {
    assert.ok(checkReceipt({ budgetCopper, result: { purchases, itemsCopper, totalCopper: itemsCopper } }).exact);
  }
  for (const option of options) verifyBill([auctionGearPurchase(option)], option.costCopper);
  assert.equal(Object.keys(full.scores).length, input.variants.length);
  const errors = [];
  const excluded = { rejectedReference: 0, otherSubclass: 0 };
  const referenceFailures = new Set(snapshot.discovery.rejectedReferenceIds);
  const check = (score, n) => {
    assert.equal(score.iterations, n);
    assert.equal(score.engine, "SimulationCraft 1210-01 · 18428cd");
    return nativeGearSimulationMeasurement(score);
  };
  for (const [precision, n] of [
    ["auction-candidate", 100],
    ["auction-finalist", 750],
  ]) {
    check(full.baseline[precision], n);
    check(bare.results[precision].baseline, n);
  }
  for (const v of input.variants) {
    const row = full.scores[v.key];
    assert.equal(row.native.key, v.key);
    assert.equal(row.native.itemId, v.change.itemId);
    if (row.native.error) errors.push({ itemId: v.change.itemId, error: row.native.error, lots: v.lots });
    if (v.level) {
      assert.equal(row.native.itemLevel, v.level);
      assert.equal(row.native.error, undefined);
      check(row.candidate, 100);
      check(row.finalist, 750);
    } else {
      assert.ok(!row.candidate && !row.finalist);
      if (referenceFailures.has(v.change.itemId)) excluded.rejectedReference += v.lots.length;
      else {
        assert.ok(name === "shoulder500" && [1, 2, 3].includes(row.native.itemSubclassId));
        excluded.otherSubclass += v.lots.length;
      }
    }
  }
  assert.equal(excluded.rejectedReference + excluded.otherSubclass + options.length, offers.length);
  const screen = variants
    .slice()
    .sort((a, b) => full.scores[b.key].candidate.dpsMean - full.scores[a.key].candidate.dpsMean)
    .slice(0, 5);
  for (const [key, precision] of [
    ["candidate", "auction-candidate"],
    ["finalist", "auction-finalist"],
  ]) {
    for (const v of screen) {
      const solo = bare.results[precision][v.key],
        batch = full.scores[v.key][key];
      check(solo, batch.iterations);
      assert.equal(solo.dpsMean, batch.dpsMean);
      assert.equal(solo.dpsError, batch.dpsError);
    }
  }
  // The result of filling this slot has no dependence on the displaced item.
  // Check that premise directly above before replaying either baseline.
  const ranked = options
    .slice()
    .sort(
      (a, b) =>
        full.scores[b.variantKey].finalist.dpsMean - full.scores[a.variantKey].finalist.dpsMean ||
        a.costCopper - b.costCopper ||
        a.id.localeCompare(b.id),
    );
  const top = ranked[0];
  const checked = options.map((o) => {
    const row = full.scores[o.variantKey];
    return (
      100 *
      Math.abs(
        row.candidate.dpsMean / full.baseline["auction-candidate"].dpsMean -
          row.finalist.dpsMean / full.baseline["auction-finalist"].dpsMean,
      )
    );
  });
  const runs = [];
  for (const empty of [false, true]) {
    const get = (selected, stage) => {
      assert.ok(selected.length <= 1);
      const precision = stage === "candidate" ? "auction-candidate" : "auction-finalist";
      const measurement = selected.length
        ? full.scores[selected[0].variantKey][stage]
        : empty
          ? bare.results[precision].baseline
          : full.baseline[precision];
      return nativeGearSimulationMeasurement(measurement);
    };
    const baseline = get([], "finalist");
    const predicted = full.scores[top.variantKey].finalist.dpsMean;
    const expected = predicted > baseline.dps ? top : null;
    const start = performance.now();
    const realClock = Date.now;
    let result;
    try {
      // Only the isolated CLI uses the valuation epoch of this archive.
      Date.now = () => Date.parse(market.fetchedAt);
      ({ result } = await assembleAuctionGear({
        searchId: name,
        objective: "dps",
        market,
        options,
        specId,
        selectedSlots,
        budgetCopper,
        loadout: empty ? loadout.filter((o) => !selectedSlots.includes(o.slotType)) : loadout,
        signal: new AbortController().signal,
        maxNewSimulations: 2000,
        simulate: async (selected) => get(selected, "candidate"),
        recheckEquipment: async (selected) => get(selected, "finalist"),
        preciseSingleCards: true,
      }));
    } finally {
      Date.now = realClock;
    }
    assert.ok(result.exhaustiveComplete);
    assert.equal(result.comparison.baselineDps, baseline.dps);
    assert.equal(result.comparison.candidateDps, Math.max(baseline.dps, predicted));
    assert.equal(result.spentCopper, expected?.costCopper ?? 0);
    assert.equal(result.purchases.length, Number(!!expected));
    const purchase = result.purchases[0];
    assert.equal(purchase?.variantKey, expected?.variantKey);
    verifyBill(result.purchases, result.spentCopper);
    if (purchase) {
      const physical = market.offers.find((o) => o.auctionId === purchase.auctionId);
      assert.equal(physical.buyoutCopper, purchase.lotCostCopper);
      assert.equal(physical.itemId, purchase.itemId);
      assert.equal(physical.quantity, purchase.quantity);
      assert.equal(auctionVariantKey(physical), purchase.variantKey);
    }
    runs.push({
      empty,
      baseline: baseline.dps,
      dps: result.comparison.candidateDps,
      spent: result.spentCopper,
      lot: purchase?.auctionId ?? null,
      item: purchase?.itemId ?? null,
      confirmed: result.bestDpsConfirmed?.purchases[0]?.auctionId ?? null,
      cachedPlannerMs: +(performance.now() - start).toFixed(2),
    });
  }
  return {
    name,
    sha256: input.sha256,
    source: market.sourceUpdatedAt,
    budgetCopper,
    lots: offers.length,
    gainMaePp: checked.reduce((a, b) => a + b, 0) / checked.length,
    excluded,
    options: options.length,
    unadmitted: offers.length - options.length,
    variants: input.variants.length,
    measured: variants.length,
    errors,
    screen: screen.map((v) => v.key),
    bestPurchase: top.variantKey,
    winnerInFive: screen.some((v) => v.key === top.variantKey),
    runs,
  };
}

// Keep the replay evidence separate from the temporary Armory input.
// Each line is a native variant keyed by its auction identity.
function compact(full, bare) {
  const { scores, ...header } = full;
  const rows = Object.entries(scores).map(([key, row]) => {
    const { itemId, itemLevel, itemSubclassId, error, metadataVersion, enhancements } = row.native;
    return JSON.stringify([
      key,
      {
        ...row,
        native: {
          key,
          itemId,
          itemLevel,
          itemSubclassId,
          error,
          ...(enhancements?.socketCount ? { metadataVersion, enhancements } : {}),
        },
      },
    ]);
  });
  return [JSON.stringify({ header, bare }), ...rows].join("\n") + "\n";
}

export function readEversongEvidence(text) {
  const [first, ...rows] = text.trimEnd().split("\n");
  const { header, bare } = JSON.parse(first);
  const scores = Object.fromEntries(rows.map((row) => JSON.parse(row)));
  assert.equal(Object.keys(scores).length, rows.length);
  return { full: { ...header, scores }, bare };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const [dir, mode = "prepare", scope] = process.argv.slice(2);
  assert.ok(dir && ["prepare", "verify"].includes(mode) && (!scope || Object.hasOwn(scopes, scope)));
  for (const name of scope ? [scope] : Object.keys(scopes)) {
    const path = (suffix) => join(dir, name + "." + suffix);
    if (mode === "prepare") {
      const { input } = prepareEversong(name);
      writeFileSync(path("input.json"), JSON.stringify(input), { mode: 0o600 });
      continue;
    }
    const read = (suffix) => JSON.parse(readFileSync(path(suffix + ".json")));
    const full = read("scores"),
      bare = read("bare");
    const report = await verifyEversong(name, full, bare);
    writeFileSync(path("audit.json"), JSON.stringify(report, null, 2) + "\n");
    writeFileSync(path("measurements.jsonl"), compact(full, bare));
    console.log(name, report.runs[1]);
  }
}
