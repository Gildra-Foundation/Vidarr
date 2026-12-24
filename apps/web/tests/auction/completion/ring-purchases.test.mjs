import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { ringUpgrades } from "../../../scripts/price-ring-upgrades.mjs";
import { replayReceipt, receiptChecker } from "../../../scripts/replay-auction-receipt.mjs";
import { parseAuctionOffers } from "../../../lib/wow/auctionMarket.ts";
import { parseAuctionListings } from "../../../lib/wow/auctionBrowser.ts";
import { summarizeAuctions } from "../../../lib/wow/auctionMarketSummary.ts";

const read = name => JSON.parse(readFileSync(new URL(
  "../../../../../standalone/retail-formulas/tests/" + name + ".json", import.meta.url), "utf8"));
const realm = read("ring_lots");
const { catalog, regional, screen } = read("ring_frost_joint");
const { receipt } = read("ring_joint_confirm");
const engine = { build: "12.1.0.69587", revision: "18428cd" };
const measurement = { engine: "SimulationCraft replay", dps: 100, dpsError: 1, iterations: 100, confidence: 95 };
const offers = parseAuctionOffers(realm);

test("indexed receipt verification matches raw data and rejects market drift", () => {
  function compare(market, commodities, plans) {
    const prices = Object.fromEntries(summarizeAuctions(parseAuctionListings(commodities, "commodities")));
    const check = receiptChecker(parseAuctionOffers(market), prices);
    for (const plan of plans) {
      const { intake, regionalRows, ...expected } = replayReceipt(plan, market, commodities);
      assert.deepEqual(check(plan), expected);
    }
    return check(receipt);
  }
  assert.equal(compare(realm, regional, screen.map(row => row.receipt)).exact, true);
  const missing = { auctions: realm.auctions.filter(lot => lot.id !== 101) };
  assert.equal(compare(missing, regional, [receipt]).exact, false);
  const expensive = structuredClone(regional);
  for (const row of expensive.auctions) if (row.item.id === 240900) row.unit_price += 20000;
  assert.equal(compare(realm, expensive, [receipt]).budgetStatus, "over");
});

test("rebuild every enhanced receipt using native socket indices and full price depth", async () => {
  const expand = ringUpgrades(offers, regional, catalog.metadata, engine);
  const key = r => JSON.stringify([r.result.purchases.map(p => [p.slotType, p.auctionId]),
    r.result.totalCopper, r.result.enhancement.configuration.slots]);
  const actual = [], expected = [];
  for (const { receipt: r } of screen) {
    if (r.result.enhancement) expected.push(key(r));
    else await expand(r, measurement, async proposal => {
      actual.push(key(proposal));
      return measurement;
    });
  }
  assert.deepEqual(actual.sort(), expected.sort());
  assert.equal(actual.length, 25);
  const pair = structuredClone(screen.find(({ receipt: r }) => r.result.purchases.length === 2 &&
    r.result.itemsCopper === 120000 && !r.result.enhancement).receipt);
  pair.budgetCopper = 207000;
  const costs = [];
  await expand(pair, measurement, async proposal => {
    costs.push(proposal.result.totalCopper);
    return measurement;
  });
  assert.equal(Math.max(...costs), 120000 + 15000 + 19000 + 23000 + 30000);
  const metadata = structuredClone(catalog.metadata);
  metadata[pair.result.purchases[0].variantKey].socket_colors[0] = 14;
  await assert.rejects(ringUpgrades(offers, regional, metadata, engine)(pair, measurement, async () => measurement),
    /Unsupported native socket/);
});
