import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
import { test } from "node:test";
import { quotePairs } from "../../../scripts/quote-ring-gems.mjs";
import { replayReceipt } from "../../../scripts/replay-auction-receipt.mjs";
import { parseAuctionListings } from "../../../lib/wow/auctionBrowser.ts";
import { summarizeAuctions } from "../../../lib/wow/auctionMarketSummary.ts";

const { market, allowed, budgetCopper } = JSON.parse(readFileSync(
  new URL("../../../../../standalone/retail-formulas/tests/ring_market.json", import.meta.url), "utf8"));
const prices = summarizeAuctions(parseAuctionListings(market, "commodities"));

test("preserve installed gems and charge only changed sockets at actual depth", () => {
  const { candidates, excluded } = quotePairs([240908, 240908], allowed, budgetCopper, prices);
  assert.deepEqual(excluded, { insufficient: 1, overBudget: 1 });
  assert.equal(candidates.length, 14);
  assert.equal(candidates[0].result.totalCopper, 0);
  assert.equal(candidates.at(-1).result.totalCopper, 120000);
  for (const candidate of candidates) {
    assert.equal(replayReceipt(candidate, { auctions: [] }, market).exact, true);
  }
  const installed = quotePairs([240892, 240892], allowed, budgetCopper, prices);
  assert.equal(installed.candidates.length, 8);
  assert.equal(installed.candidates[0].result.totalCopper, 0);
  assert.deepEqual(installed.candidates[0].result.enhancement.configuration.consumables, []);
});

test("missing stock, unknown gems and an empty budget do not create free upgrades", () => {
  for (const [budget, book] of [[0, prices], [budgetCopper, new Map()]]) {
    const { candidates } = quotePairs([240908, 240908], allowed, budget, book);
    assert.equal(candidates.length, 1);
  }
  assert.throws(() => quotePairs([1, 2], [3], budgetCopper, prices), /unsupported_gem/);
});
