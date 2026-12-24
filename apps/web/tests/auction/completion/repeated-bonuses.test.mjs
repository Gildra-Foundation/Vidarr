import assert from "node:assert/strict";
import test from "node:test";
import { parseAuctionItemReference } from "../../../lib/wow/auctionItemReference.ts";
import { auctionVariantKey } from "../../../lib/wow/auctionItemVariant.ts";
import { matchAuctionVariant, parseAuctionOffers } from "../../../lib/wow/auctionMarket.ts";
import { normalizeGearCandidate } from "../../../lib/wow/gearCandidates.ts";
import { context, record, harness, market } from "../reliability/market-harness.mjs";

const lot = (id, bonus_lists) => ({
  id, buyout: id * 100, quantity: 1, item: { id: 1, bonus_lists },
});

test("repeated Live bonuses survive intake, candidate creation and variant matching", () => {
  const offers = parseAuctionOffers({ auctions: [
    lot(1, [12854, 13440]), lot(2, [12854, 12854, 13440]), lot(3, Array(10).fill(13575)),
  ] });
  assert.equal(offers.length, 3);
  assert.notEqual(auctionVariantKey(offers[0]), auctionVariantKey(offers[1]));
  const entity = record();
  entity.tooltip.blocks.push({type: "item_variants", entries: offers.map(o => ({
    key: auctionVariantKey(o), item_level: 100, context_id: o.contextId, bonus_list_ids: o.bonusIds,
  }))});
  const candidate = normalizeGearCandidate(entity, context("WRIST"));
  assert.equal(candidate.variants.length, 3);
  for (const offer of offers) {
    const variant = matchAuctionVariant(offer, candidate);
    assert.deepEqual(variant.bonusIds, offer.bonusIds);
    assert.equal(variant.key, auctionVariantKey(offer));
  }
  assert.equal(offers[2].bonusIds.length, 10);
  assert.throws(() => parseAuctionOffers({auctions:[lot(1,[0,0])]}), /invalid_market_response/);
  assert.throws(() => parseAuctionOffers({auctions:[lot(1,[]),lot(1,[])]}), /invalid_market_response/);
});

test("the snapshot runner scores the repeated variant and keeps its lot price", async () => {
  const h = await harness();
  h.state.market = market(parseAuctionOffers({ auctions:[lot(2, [12854,12854,13440])] }));
  const {result} = await h.start();
  assert.equal(result.items.length, 1);
  assert.equal(result.items[0].auctionId, 2);
  assert.equal(result.items[0].lotCostCopper, 200);
  assert.equal(result.items[0].evaluation, "upgrade");
});

test("the Blizzard preview keeps the exact list within the native limit", () => {
  const preview = bonus_list => parseAuctionItemReference({id: 159459, required_level: 70, preview_item: {
    item: {id: 159459}, bonus_list, level: {value: 73}, stats: [{type: {type:"STAMINA"}, value:25}],
  }}, 159459);
  assert.deepEqual(preview([12854,12854,13440]).offer.bonusIds, [12854,12854,13440]);
  assert.equal(preview(Array(21).fill(12854)), null);
});
