import { verifiedNonEquipmentClass } from "../lib/wow/auctionItemReference.ts";
import assert from "node:assert/strict";
import { hash } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { gunzipSync } from "node:zlib";
import { fileURLToPath, pathToFileURL } from "node:url";
import { parseAuctionSnapshotRows, assertFreshMarket } from "../lib/wow/auctionMarket.ts";
import { parseAuctionListings } from "../lib/wow/auctionBrowser.ts";
import { summarizeAuctions } from "../lib/wow/auctionMarketSummary.ts";
import { createAuctionGearDiscovery, auctionGearDiscoveryCoverage } from "../lib/wow/auctionGearDiscovery.ts";
import { auctionVariantKey, auctionVariantChange } from "../lib/wow/auctionItemVariant.ts";
import { prepareEversong } from "./replay-auction-eversong.mjs";
import { endpoint } from "./capture-auction-market.mjs";

export const archive =
  process.env.GILDRA_REGION_ARCHIVE ||
  fileURLToPath(new URL("../tests/auction/completion/fixtures/eu-20261224/", import.meta.url));
export function readMarket(dir = archive, { originalOffers = false } = {}) {
  const manifest = JSON.parse(readFileSync(join(dir, "manifest.json")));
  const { region, files } = manifest;
  assert.equal(manifest.version, 1);
  assert.ok(files.length > 1 && files[0].id === null);
  assert.equal(new Set(files.map((f) => f.id)).size, files.length);
  assert.equal(new Set(files.map((f) => f.sourceUpdatedAt)).size, 1, "different market updates");
  const realms = new Map();
  let prices;
  for (const { id, rows, sourceUpdatedAt, capturedAt, sha256 } of files) {
    endpoint(region, id);
    const now = Date.parse(capturedAt);
    assert.ok(Number.isFinite(now));
    assertFreshMarket({ sourceUpdatedAt }, now);
    const bytes = gunzipSync(readFileSync(join(dir, (id ?? "commodities") + ".json.gz")), {
      maxOutputLength: 64 * 1024 * 1024,
    });
    assert.equal(hash("sha256", bytes), sha256);
    const raw = JSON.parse(bytes);
    assert.equal(raw.auctions.length, rows);
    if (id === null) {
      prices = Object.fromEntries(summarizeAuctions(parseAuctionListings(raw, "commodities")));
    } else {
      const market = {
        ...parseAuctionSnapshotRows(raw),
        id: region + ":" + id + ":" + sha256,
        region,
        connectedRealmId: id,
        sourceUpdatedAt,
        fetchedAt: capturedAt,
      };
      if (originalOffers) {
        // The importer sorts bonus IDs for matching. SimC must see the
        // physical sequence, including repeats, from these same verified bytes.
        const bonuses = new Map(raw.auctions.map((a) => [a.id, a.item.bonus_lists ?? []]));
        market.originalOffers = market.offers.map((o) => ({ ...o, bonusIds: bonuses.get(o.auctionId) }));
      }
      realms.set(id, market);
    }
  }
  return { manifest, prices, realms };
}

export function prepareRegion(input, ids = new Set([240948, 258911]), slot = "neck") {
  const { manifest, realms } = input;
  const { input: actor } = prepareEversong("neck100-v3");
  const chosen = new Map();
  for (const market of realms.values()) {
    for (const o of market.offers) {
      if (!ids.has(o.itemId)) continue;
      const key = auctionVariantKey(o),
        change = auctionVariantChange(o, slot);
      if (chosen.has(key)) assert.deepEqual(chosen.get(key).change, change);
      chosen.set(key, { key, change });
    }
  }
  const variants = [...chosen.values()].sort((a, b) => a.key.localeCompare(b.key));
  const sha256 = hash("sha256", JSON.stringify([actor.sha256, manifest, variants]));
  return { ...actor, sha256, variants };
}

const fixture = (name) => JSON.parse(readFileSync(join(archive, name + ".json")));
export function prepareReferences(refs, slot = "neck") {
  return {
    sha256: hash("sha256", JSON.stringify(refs)),
    spec: "fury-warrior",
    variants: refs.map((r) => ({
      key: auctionVariantKey(r.offer),
      change: auctionVariantChange(r.offer, slot),
    })),
  };
}

export function classify(region) {
  const facts = JSON.parse(gunzipSync(readFileSync(join(archive, "classes.json.gz"))));
  assert.deepEqual(
    facts.sources,
    region.manifest.files.filter((f) => f.id).map((f) => f.sha256),
  );
  assert.deepEqual(facts.versions, ["12.1.0.69587", "12.1.5.70783"]);
  const fallback = fixture("class-references");
  assert.deepEqual(fallback.sources, facts.sources);
  assert.equal(fallback.region, region.manifest.region);
  const summary = [];
  for (const market of region.realms.values()) {
    const start = performance.now();
    const state = createAuctionGearDiscovery(market, Number.MAX_SAFE_INTEGER);
    const cold = performance.now() - start;
    const coverage = auctionGearDiscoveryCoverage(state);
    assert.ok(coverage.balanced && coverage.sourceBalanced);
    const counts = { fallback: 0, unknown: 0, nonGear: 0, gear: 0, gearUnsupported: 0, neck: 0 };
    const supported = new Set([...state.offers.values()].flat().map((o) => o.auctionId));
    const ids = new Set();
    for (const lot of market.offers) {
      const [a, b] = facts.items[lot.itemId];
      if (!a || !b || a.some((v, i) => v !== b[i])) {
        const current = verifiedNonEquipmentClass(fallback.facts[lot.itemId] ?? {}, lot.itemId);
        if (current !== undefined && (!a || a[0] === current) && (!b || b[0] === current)) {
          counts.nonGear++;
          counts.fallback++;
        } else counts.unknown++;
        continue;
      }
      if (![2, 4].includes(a[0])) {
        counts.nonGear++;
        continue;
      }
      counts.gear++;
      if (!supported.has(lot.auctionId)) counts.gearUnsupported++;
      if (a[2] === 2) counts.neck++;
      ids.add(lot.itemId);
    }
    assert.equal(counts.gear + counts.unknown + counts.nonGear, market.offers.length);
    const budgets = [];
    for (const cap of [100, 500, 10000]) {
      const budget = cap * 10000;
      const before = performance.now();
      const next = createAuctionGearDiscovery(market, budget);
      const c = auctionGearDiscoveryCoverage(next);
      assert.ok(c.balanced && c.sourceBalanced);
      assert.equal(c.affordableLots, market.offers.filter((o) => o.buyoutCopper <= budget).length);
      budgets.push({ cap, lots: c.affordableLots, variants: next.offers.size, ms: performance.now() - before });
    }
    summary.push({
      realm: market.connectedRealmId,
      ...market.intake,
      ...counts,
      gearIDs: ids.size,
      variants: state.offers.size,
      unsupported: coverage.unsupportedModifierLots,
      cold,
      budgets,
    });
  }
  return summary;
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const region = readMarket();
  const input = prepareRegion(region);
  if (process.argv[2]) {
    for (const [name, data] of [
      ["region", input],
      ["refs", prepareReferences(fixture("references"))],
    ])
      writeFileSync(join(process.argv[2], name + ".input.json"), JSON.stringify(data), { mode: 0o600 });
  }
  console.log(
    JSON.stringify({
      classes: classify(region),
      variants: input.variants.length,
      commodities: Object.keys(region.prices).length,
      peakKiB: process.resourceUsage().maxRSS,
    }),
  );
}
