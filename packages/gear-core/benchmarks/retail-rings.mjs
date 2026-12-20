/** Compare the entire sequence, physical receipts, prices, and cursor restoration. */
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

const [root, fixture, expected] = process.argv.slice(2);
const lib = pathToFileURL(resolve(root, "apps/web/lib/wow/auctionGearEnhancedLoadouts.ts"));
const { createAuctionGearEnhancedLoadoutIterator } = await import(lib);
const input = JSON.parse(readFileSync(fixture, "utf8"));
assert.ok(input.options.length && input.options.every(x => x.candidate.slotType === "FINGER_1"));
input.selectedSlots = ["FINGER_1", "FINGER_2"];
input.options.push(...input.options.map(o => ({
  ...o, id: o.id + "-second", candidate: { ...o.candidate, slotType: "FINGER_2" },
})));
const signal = new AbortController().signal;
async function run(size, audit = false) {
  const digest = createHash("sha256");
  const start = performance.now();
  let it = createAuctionGearEnhancedLoadoutIterator(input);
  let state = it.initialState(), count = 0, batches = 0;
  const built = performance.now();
  while (!state.exhausted) {
    const b = await it.nextBatch(state, {signal, maxAssignments: size, maxResults: size});
    count += b.loadouts.length;
    state = b.state;
    if (audit) {
      for (const row of b.loadouts) digest.update(JSON.stringify([
        row.options.map(o => [o.id,o.auctionId,o.quantity]), row.spentCopper, row.remainingCopper,
        row.removedSlots, row.loadout.map(i => [i.slotType,i.itemId]),
      ]));
      if (++batches === 3) it = createAuctionGearEnhancedLoadoutIterator(input);
    }
  }
  const end = performance.now();
  return {visited: state.visited, count, signature: digest.digest("hex"),
    prepare: built-start, walk: end-built, total: end-start};
}
const {signature, visited, count} = await run(128, true);
if (expected) assert.equal(signature, expected);
assert.equal((await run(27,true)).signature, signature);
const rows = [];
for (let i=-3; i<11; i++) {
  const row = await run(128);
  assert.equal(row.count, count);
  assert.equal(row.visited, visited);
  if (i>=0) rows.push(row);
}
const median = key => +rows.map(row=>row[key]).sort((a,b)=>a-b)[5].toFixed(3);
console.log(JSON.stringify({signature, visited, count, trials:rows.length,
  prepareMs:median("prepare"), walkMs:median("walk"), totalMs:median("total")}));
