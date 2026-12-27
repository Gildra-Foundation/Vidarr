import assert from "node:assert/strict";
import { test } from "node:test";
import { prepare, selectPrepared } from "../../../scripts/session-auction-fury90.mjs";
import { select } from "../../../scripts/select-auction-fury90.mjs";

function data() {
  const identity = { snapshot: "EU", realm: 123 };
  const offers = [3, 10, 4].map((auctionId) => ({
    auctionId, quantity: 1, buyoutCopper: auctionId * 100, bonusIds: [9, 2],
  }));
  const raw = { ...identity, total: 3, counts: { skipped: 1 },
    admitted: [3, 4].map((id) => ({ lot: [id, id * 100, 1], change: {} })) };
  const source = { ...identity, offers, prices: {}, records: new Map() };
  return { raw, source };
}

test("keep both physical copies and original commodity ladders through selection", () => {
  const { raw, source } = data();
  const prepared = prepare(source, raw);
  let calls = 0;
  const [scope] = selectPrepared([prepared], (market, row) => {
    calls++;
    assert.equal(row, raw);
    assert.equal(market.records, source.records);
    return select(market, [], new Map([["{}", null]]), {}, row);
  });
  assert.equal(calls, 1);
  assert.deepEqual(scope.row.counts, { skipped: 1, unresolved: 2, eligible: 0 });
  assert.deepEqual(raw.counts, { skipped: 1 });
  assert.equal(scope.source.prices, source.prices);
  assert.equal(scope.source.offers.length, 2);
  assert.equal(scope.source.offers[1], source.offers[2]);
  assert.deepEqual(scope.source.offers[0].bonusIds, [9, 2]);
  assert.equal(scope.source.records, undefined);
});

test("reject missing or duplicate physical auction IDs", () => {
  const { raw, source } = data();
  assert.throws(() => prepare({ ...source, offers: source.offers.slice(0, 2) }, raw));
  raw.admitted.push(raw.admitted[0]);
  assert.throws(() => prepare(source, raw));
});
