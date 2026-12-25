import test from "node:test";
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import { readMarket } from "../../../scripts/replay-auction-region.mjs";
import { quoteUpgrades, upgradePlan } from "../../../scripts/replay-auction-ring-upgrades.mjs";
const dir = fileURLToPath(new URL("./fixtures/eu-20261225-0022", import.meta.url));
const region = readMarket(dir);
const plans = [251, 72].map((spec) => upgradePlan(region, spec, dir));
test("EU hosts share commodity depth and fail on insufficient stock", () => {
  const host = { items: [["gem", 115803]] },
    hosts = [host, host];
  const [sale] = quoteUpgrades(
    {
      115803: {
        ladder: [
          [100, 1],
          [200, 1],
        ],
      },
    },
    hosts,
  );
  assert.equal(sale.quantity, 2);
  assert.equal(sale.quotedCopper, 300);
  assert.equal(quoteUpgrades({ 115803: { ladder: [[100, 1]] } }, hosts), null);
});
test("every physical EU offer has a disposition and the legal receipts replay on both profiles", () => {
  assert.notEqual(plans[0].input.sha256, plans[1].input.sha256);
  for (const { input, counts, markets } of plans) {
    assert.deepEqual(counts, {
      admitted: 607,
      reference_mismatch: 312,
      effects_unverified: 50,
      race_restricted: 3,
    });
    assert.deepEqual(
      markets.map((m) => [m.realm, m.rows.length]),
      [
        [1925, 148],
        [1403, 92],
      ],
    );
    assert.equal(input.variants.length, 13);
    assert.equal(Object.keys(input.cases).length, 241);
    assert.equal(Object.values(input.cases).filter((hs) => hs.some((h) => h?.items.length)).length, 190);
  }
});
