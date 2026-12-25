// M52 single substitution diagnostic. No purchase recommendation from 100 fights.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { readMarket } from "./replay-auction-region.mjs";
import { receiptItems } from "./replay-auction-role-proof.mjs";
import { auctionVariantKey } from "../lib/wow/auctionItemVariant.ts";

const market = readMarket("tests/auction/completion/fixtures/us-20261225-0018");
const { offers } = market.realms.get(3676);
const key = "auction:e28bada5c76d9e11bb260df5d53aa0bf";
const budget = 12500000;
const stock = offers
  .filter((o) => o.itemId === 219672 && auctionVariantKey(o) === key && o.buyoutCopper <= budget)
  .sort((a, b) => a.buyoutCopper - b.buyoutCopper || a.auctionId - b.auctionId);
assert.equal(stock.length, 2);
const [header, ...lines] = readFileSync(process.argv[2], "utf8").trimEnd().split("\n");
assert.equal(header, "spec,slot,base,deck,gainPct,uptimePct,build,player");
const profiles = new Map(),
  builds = new Set(),
  uptimes = [];
for (const line of lines) {
  const [spec, slot, b, d, g, u, build, player, ...extra] = line.split(",");
  assert.equal(extra.length, 0);
  assert.ok(["trinket1", "trinket2"].includes(slot));
  for (const hash of [build, player]) assert.match(hash, /^[0-9a-f]{64}$/);
  builds.add(build);
  const [base, deck, gain, uptime] = [b, d, g, u].map(Number);
  assert.ok([base, deck, gain, uptime].every(Number.isFinite));
  assert.ok(base > 0 && deck > 0 && Math.abs(100 * (deck / base - 1) - gain) < 1e-8);
  assert.ok(uptime >= 0 && uptime <= 100);
  uptimes.push(uptime);
  const profile = profiles.get(spec) ?? { base, player, slots: new Map() };
  assert.equal(profile.base, base);
  assert.equal(profile.player, player);
  assert.ok(!profile.slots.has(slot));
  profile.slots.set(slot, gain);
  profiles.set(spec, profile);
  for (const lot of stock) {
    const receipt = {
      key: slot === "trinket1" ? key + "+" : "+" + key,
      auctions: [lot.auctionId],
      copper: lot.buyoutCopper,
    };
    assert.deepEqual(receiptItems(receipt, offers, auctionVariantKey, budget), [219672]);
  }
}
assert.equal(builds.size, 1);
assert.equal(profiles.size, 38);
assert.equal(lines.length, 76);
const best = [...profiles.values()].map((p) => Math.max(...p.slots.values()));
console.log(
  JSON.stringify({
    lots: stock.map((o) => [o.auctionId, o.buyoutCopper]),
    positiveProfiles: best.filter((g) => g > 0).length,
    rangeBestPct: [Math.min(...best), Math.max(...best)],
    procs: uptimes.filter((u) => u > 0).length,
    rangeUptimePct: [Math.min(...uptimes), Math.max(...uptimes)],
  }),
);
