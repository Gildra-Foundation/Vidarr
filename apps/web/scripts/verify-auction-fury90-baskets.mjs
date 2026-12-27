// M96. Retained jewelry only. Rebuild regional prices and eligible choices
// from the original market files and pinned native equipment.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { snapshots } from "./replay-auction-fury81.mjs";
import { choices, region } from "./replay-auction-fury90-gems.mjs";
import { readMarket } from "./replay-auction-region.mjs";
import { equippedGear, receiptLines, replay, retainedBasket, retainedEquipment } from "./verify-auction-fury90-gems.mjs";

function market(snapshot, slots) {
  assert.ok(snapshots.includes(snapshot), "unknown snapshot");
  const { prices, realms } = readMarket(join("tests/auction/completion/fixtures", snapshot));
  return { prices, realms, goods: region(slots, prices) };
}

export function baskets(bytes, gear, load) {
  const groups = new Map(), results = [];
  for (const { plan, summary } of receiptLines(bytes)) {
    retainedBasket(plan);
    const { snapshot } = plan;
    results.push(summary);
    if (!groups.has(snapshot)) groups.set(snapshot, []);
    groups.get(snapshot).push(plan);
  }
  for (const [snapshot, plans] of groups) {
    const { prices, realms, goods } = load(snapshot);
    for (const plan of plans) {
      assert.ok(realms.has(plan.realm), "unknown realm");
      replay(plan, gear, new Map(), goods, prices, retainedEquipment);
    }
  }
  return results;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const [folder, file] = process.argv.slice(2);
  const gear = equippedGear(folder), slots = choices(gear);
  const rows = baskets(readFileSync(file), gear, snapshot => market(snapshot, slots));
  for (const row of rows) console.log(JSON.stringify(row));
}
