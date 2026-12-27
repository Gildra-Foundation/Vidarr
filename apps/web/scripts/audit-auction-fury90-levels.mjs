// Gather unresolved equip requirements and independently classify out-of-catalog
// buyouts. Do not grant the character a profession or any other missing state.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { gunzipSync } from "node:zlib";
import { markets } from "./replay-auction-fury81.mjs";
import { classify } from "./replay-auction-fury90.mjs";

for (const { snapshot, realm, records, offers } of markets()) {
  const path = join("tests/auction/completion/fixtures", snapshot, "classes.json.gz");
  const { items, versions } = JSON.parse(gunzipSync(readFileSync(path)));
  assert.deepEqual(versions, ["12.1.0.69587", "12.1.5.70783"]);
  const excluded = {}, requirements = [];
  for (const offer of offers) {
    const reason = classify(offer, records);
    const { auctionId, itemId, modifiers, bonusIds } = offer;
    if (reason === "outsideGearCatalog") {
      const [old, recent] = items[itemId];
      assert.ok(old || recent, "missing both item classes");
      const key = [old?.[0], recent?.[0]].join("/");
      assert.ok(![old?.[0], recent?.[0]].some((c) => c === 2 || c === 4), "unclassified weapon or armor");
      excluded[key] = (excluded[key] ?? 0) + 1;
    } else if (reason === "equip_requirements_unverified") {
      const facts = records.get(itemId).payload;
      const restrictions = ["RequiredSkill", "RequiredSkillRank", "RequiredAbility", "MinFactionID", "RequiredHoliday"]
        .map((field) => Number(facts[field]));
      assert.ok(restrictions.every(Number.isSafeInteger));
      requirements.push({ auctionId, itemId, modifiers, bonusIds, restrictions });
    }
  }
  console.log(JSON.stringify({ snapshot, realm, versions, excluded, requirements }));
}
