// M96. Retained jewelry only. Rebuild regional prices and eligible choices
// from the original market files and pinned native equipment.
import assert from "node:assert/strict";
import { hash } from "node:crypto";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { snapshots } from "./replay-auction-fury81.mjs";
import { choices, region } from "./replay-auction-fury90-gems.mjs";
import { readMarket } from "./replay-auction-region.mjs";
import { equippedGear, replay } from "./verify-auction-fury90-gems.mjs";

function market(snapshot, slots) {
  assert.ok(snapshots.includes(snapshot), "unknown snapshot");
  const { prices, realms } = readMarket(join("tests/auction/completion/fixtures", snapshot));
  return { prices, realms, goods: region(slots, prices) };
}

function retained({ parts, cost }) {
  assert.deepEqual(parts, [], "equipment purchase");
  assert.equal(cost, 0, "equipment cost");
  return { cost };
}

export function baskets(bytes, gear, load) {
  const groups = new Map(), results = [];
  const decoder = new TextDecoder("utf-8", { fatal: true });
  for (let start = 0; start < bytes.length;) {
    const lf = bytes.indexOf(10, start);
    const line = bytes.subarray(start, lf < 0 ? bytes.length : lf);
    start += line.length + 1;
    const plan = JSON.parse(decoder.decode(line));
    const { snapshot, enhancements } = plan;
    assert.ok(Array.isArray(enhancements) && enhancements.length, "empty basket");
    for (const entry of enhancements) {
      assert.ok(Array.isArray(entry) && entry.length === 4, "invalid enhancement");
      assert.ok(["NECK", "FINGER_1", "FINGER_2"].includes(entry[0]), "invalid host");
    }
    const index = results.length;
    results.push({ receipt: hash("sha256", line), index, total: plan.total });
    if (!groups.has(snapshot)) groups.set(snapshot, []);
    groups.get(snapshot).push(plan);
  }
  for (const [snapshot, plans] of groups) {
    const { prices, realms, goods } = load(snapshot);
    for (const plan of plans) {
      assert.ok(realms.has(plan.realm), "unknown realm");
      replay(plan, gear, new Map(), goods, prices, retained);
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
