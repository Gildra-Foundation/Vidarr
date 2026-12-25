import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { gunzipSync } from "node:zlib";
import {
  auctionGearDiscoveryCoverage,
  createAuctionGearDiscovery,
  discoverySlotNormalizer,
  variantEntity,
} from "../lib/wow/auctionGearDiscovery.ts";
import { auctionVariantChange } from "../lib/wow/auctionItemVariant.ts";
import { auctionSummarySlotMatch } from "../lib/wow/gearCompatibility.ts";
import { normalizeGearCandidate } from "../lib/wow/gearCandidates.ts";
import { auctionGearSlots } from "../lib/wow/auctionGearSelection.ts";
import { verifiedNonEquipmentClass } from "../lib/wow/auctionItemReference.ts";
import { catalogRestrictions, context } from "./replay-auction-necklaces.mjs";
import { readMarket } from "./replay-auction-region.mjs";

const budget = 12500000;
const native = process.argv[2] === "prepare-native";
function index(snapshot) {
  const path = join("tests/auction/completion/fixtures", snapshot);
  const market = readMarket(path);
  const catalog = catalogRestrictions(market, path, true);
  const facts = JSON.parse(gunzipSync(readFileSync(join(path, "classes.json.gz"))));
  const fallbackPath = join(path, "class-references.json");
  const fallback = existsSync(fallbackPath) ? JSON.parse(readFileSync(fallbackPath)) : undefined;
  if (fallback) {
    assert.equal(fallback.region, market.manifest.region);
    assert.deepEqual(fallback.sources, facts.sources);
  }
  function classify(id) {
    const [a, b] = facts.items[id];
    if (a && b && JSON.stringify(a) === JSON.stringify(b)) {
      if (![2, 4].includes(a[0])) return "nonGear";
      return catalog.has(id) ? "equipment" : "missingRequirements";
    }
    const current = verifiedNonEquipmentClass(fallback?.facts[id] ?? {}, id);
    return current !== undefined && (!a || a[0] === current) && (!b || b[0] === current)
      ? "nonGear"
      : "unknownClass";
  }
  const variants = new Map(),
    realms = [];
  for (const [realm, m] of market.realms) {
    const state = createAuctionGearDiscovery(m, budget);
    const coverage = auctionGearDiscoveryCoverage(state);
    assert.ok(coverage.balanced && coverage.sourceBalanced);
    const counts = {
      realm,
      ...m.intake,
      overBudget: m.offers.length - coverage.affordableLots,
      nonGear: 0,
      unknownClass: 0,
      missingRequirements: 0,
      unsupported: 0,
      equipment: 0,
    };
    for (const [id, n] of state.unsupportedLotsByItem) {
      const reason = classify(id);
      counts[reason === "equipment" ? "unsupported" : reason] += n;
    }
    for (const [key, offers] of state.offers) {
      const lot = offers[0],
        reason = classify(lot.itemId);
      counts[reason] += offers.length;
      if (reason !== "equipment") continue;
      if (!variants.has(key))
        variants.set(key, { entity: variantEntity(catalog.get(lot.itemId), lot), offer: lot, lots: [] });
      variants.get(key).lots.push([realms.length, offers.length]);
    }
    const { total, realm: _, ...bins } = counts;
    assert.equal(
      Object.values(bins).reduce((a, b) => a + b, 0),
      total,
    );
    realms.push(counts);
  }
  return { variants, realms };
}

// The previous routing algorithm is retained only as a parity control.
function original({ selectedSlots, context }) {
  return (entity) => {
    const [slot, ...others] = selectedSlots;
    const first = normalizeGearCandidate(entity, context(slot)),
      candidates = [first];
    for (const s of others) {
      if (
        first.rejectionReasons.includes("specialization_unverified") ||
        auctionSummarySlotMatch(first.inventoryType, [s]) !== false
      )
        candidates.push(normalizeGearCandidate(entity, context(s)));
    }
    return candidates;
  };
}

function evaluate({ variants, realms }, row, normalize, probes) {
  const bySlot = new Map(
    auctionGearSlots.map((slotType) => [
      slotType,
      {
        ...context,
        slotType,
        specId: row.id,
        classId: row.classId,
        raceId: row.race,
        faction: [2, 6, 8, 10].includes(row.race) ? "HORDE" : "ALLIANCE",
      },
    ]),
  );
  const route = normalize({ selectedSlots: auctionGearSlots, context: (slot) => bySlot.get(slot) });
  const counts = realms.map(({ realm }) => ({
    realm,
    eligible: 0,
    unverified: 0,
    rejected: 0,
    variants: 0,
    unknownRequirements: {},
  }));
  const digest = createHash("sha256");
  const start = performance.now();
  for (const [key, { entity, offer, lots }] of variants) {
    const candidates = route(entity);
    digest.update(JSON.stringify([key, candidates.map((c) => [c.slotType, c.eligible, c.rejectionReasons])]));
    const pending = candidates.some(
      (c) =>
        c.itemClassId < 0 ||
        c.itemSubclassId < 0 ||
        c.inventoryType < 0 ||
        (c.rejectionReasons.some((r) => r.endsWith("_unverified") || r === "simulation_variant_missing") &&
          !c.rejectionReasons.some((r) => r === "slot_mismatch" || r === "armor_specialization_mismatch")),
    );
    const reason = candidates.some((c) => c.eligible) ? "eligible" : pending ? "unverified" : "rejected";
    if (probes && reason === "eligible") {
      const candidate = candidates.find((c) => c.eligible);
      const slot = candidate.slotType.toLowerCase().replace(/^(trinket|finger)_/, "$1");
      probes.push({
        key,
        change: auctionVariantChange(offer, slot),
        inventoryType: candidate.inventoryType,
        itemClassId: candidate.itemClassId,
        itemSubclassId: candidate.itemSubclassId,
        lots: lots.map(([index, n]) => [realms[index].realm, n]),
      });
    }
    for (const [index, n] of lots) {
      counts[index][reason] += n;
      if (reason === "eligible") counts[index].variants++;
      if (reason === "unverified") {
        const flags = ["RequiredSkill", "RequiredAbility", "MinFactionID", "RequiredHoliday"].filter(
          (field) => Number(entity.payload[field]) > 0,
        );
        const reasonKey = flags.join("+") || "other";
        const requirements = counts[index].unknownRequirements;
        requirements[reasonKey] = (requirements[reasonKey] ?? 0) + n;
      }
    }
  }
  const ms = performance.now() - start;
  counts.forEach(({ eligible, unverified, rejected }, i) =>
    assert.equal(eligible + unverified + rejected, realms[i].equipment),
  );
  return { counts, digest: digest.digest("hex"), ms };
}
const actors = process.env.GILDRA_AUCTION_ARMORY_CONTROLS
  ? JSON.parse(readFileSync(process.env.GILDRA_AUCTION_ARMORY_CONTROLS))
  : JSON.parse(gunzipSync(readFileSync("tests/auction/completion/fixtures/role-market-m41.json.gz"))).controls;
// These two are eligibility-only controls. Their native damage model is unavailable.
actors.push(
  { spec: "holy-paladin", id: 65, classId: 2, race: 1 },
  { spec: "mistweaver-monk", id: 270, classId: 10, race: 1 },
);
assert.equal(actors.length, 40);
assert.equal(new Set(actors.map((a) => a.id)).size, 40);
const csv = [
  "snapshot,realm,spec,gear_lots,eligible_lots,unverified_lots,rejected_lots,eligible_variants,unverified_fields",
];
for (const snapshot of ["eu-20261225-0622", "us-20261225-0018"]) {
  const data = index(snapshot);
  const rows = [];
  console.log(snapshot, data.variants.size, JSON.stringify(data.realms));
  for (const [i, row] of actors.entries()) {
    if (native) {
      if (row.id === 65 || row.id === 270) continue;
      const variants = [];
      const result = evaluate(data, row, discoverySlotNormalizer, variants);
      assert.equal(
        variants.reduce((total, v) => total + v.lots.reduce((sum, [, n]) => sum + n, 0), 0),
        result.counts.reduce((sum, c) => sum + c.eligible, 0),
      );
      writeFileSync(
        join(process.env.GILDRA_CATALOG_AUDIT, snapshot + "." + row.spec + ".input.json"),
        JSON.stringify({ spec: row.spec, characterLevel: 90, digest: result.digest, variants }),
      );
      console.log(snapshot, row.spec, variants.length);
      continue;
    }
    const order = i % 2 ? [original, discoverySlotNormalizer] : [discoverySlotNormalizer, original];
    const results = new Map(order.map((fn) => [fn, evaluate(data, row, fn)]));
    const prior = results.get(original),
      current = results.get(discoverySlotNormalizer);
    assert.equal(prior.digest, current.digest);
    assert.deepEqual(prior.counts, current.counts);
    for (const [j, c] of current.counts.entries()) {
      const reasons = Object.entries(c.unknownRequirements).sort();
      assert.equal(
        reasons.reduce((sum, [, n]) => sum + n, 0),
        c.unverified,
      );
      csv.push(
        [
          snapshot,
          c.realm,
          row.spec,
          data.realms[j].equipment,
          c.eligible,
          c.unverified,
          c.rejected,
          c.variants,
          reasons.map(([k, n]) => k + "=" + n).join("|"),
        ].join(","),
      );
    }
    rows.push({ spec: row.spec, ...current, previousMs: prior.ms });
    console.log(snapshot, row.spec, Math.round(prior.ms), Math.round(current.ms));
  }
  if (native) continue;
  writeFileSync(
    join(process.env.GILDRA_CATALOG_AUDIT, snapshot + ".catalog.json"),
    JSON.stringify({
      snapshot,
      budget,
      variants: data.variants.size,
      realms: data.realms,
      rows,
      maxRssKiB: process.resourceUsage().maxRSS,
    }),
  );
}

if (!native) {
  assert.equal(csv.length, 281);
  writeFileSync(join(process.env.GILDRA_CATALOG_AUDIT, "market-role-m42.csv"), csv.join("\n") + "\n");
}
