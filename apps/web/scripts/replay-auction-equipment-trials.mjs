// Compare independent native and offline metadata streams through gear-core.
import { checkStagedPurchase, thresholdReceipts } from "./auction-trial-sets.mjs";
import assert from "node:assert/strict";
import { hash } from "node:crypto";
import { createReadStream, readFileSync, writeFileSync, openSync, writeSync, closeSync, renameSync } from "node:fs";
import { join } from "node:path";
import { createInterface } from "node:readline";
import { gunzipSync } from "node:zlib";
import { readMarket } from "./replay-auction-region.mjs";
import { catalogRestrictions } from "./replay-auction-necklaces.mjs";
import { auctionGearSlots } from "../lib/wow/auctionGearSelection.ts";
import { createAuctionGearDiscovery } from "../lib/wow/auctionGearDiscovery.ts";
import { preparedEquipment, resolveEquipment, validateGearLoadout } from "../lib/wow/gearCompatibility.ts";
import { setState, trialSlots, trialLots } from "../lib/wow/auctionEquipmentTrial.ts";
import limits from "../data/wow/auction-enhancements/equipment-limits.json" with { type: "json" };
import db from "../tests/auction/completion/fixtures/role-equipment-m57.json" with { type: "json" };

const [plans, input, target, option] = process.argv.slice(2);
assert.ok(!option || option === "--donor-equipment");
assert.ok(plans && input && target, "expected plans, answers.txt or native, output prefix");
const native = input === "native";
const answers = native
  ? null
  : createInterface({ input: createReadStream(input), crlfDelay: Infinity })[Symbol.asyncIterator]();
const budget = 12500000;
const fixtures = "tests/auction/completion/fixtures";
const actors = JSON.parse(gunzipSync(readFileSync(join(fixtures, "role-market-m41.json.gz")))).controls;
// M16 synthetic donors. Only gear crosses specialization boundaries.
for (const [spec, id, classId, source] of [
  ["holy-paladin", 65, 2, "protection-paladin"],
  ["mistweaver-monk", 270, 10, "windwalker-monk"],
]) {
  const donor = actors.find((a) => a.spec === source);
  assert.equal(donor.classId, classId);
  actors.push({ spec, id, classId, ...(option ? { equipment: donor.equipment, donor: source } : {}) });
}
actors.sort((a, b) => (a.spec < b.spec ? -1 : 1));
const start = performance.now();
const seed = openSync(target + ".jsonl.tmp", "w");
const stream = openSync(target + ".candidates.tmp", "w");
const emit = (r) => writeSync(stream, JSON.stringify(r) + "\n");
const csv = [];
const receipts = [];
let staged = 0;
const projection = (slotType, itemId, inventoryType, itemSubclassId, uniqueEquipped, setId, limitCategoryId) => ({
  slotType,
  itemId,
  inventoryType,
  itemSubclassId,
  uniqueEquipped,
  setId,
  limitCategoryId,
  limitQuantity: limits.quantities[limitCategoryId],
});
function owned(actor) {
  if (!actor.equipment) return;
  const slots = actor.donor && trialSlots(actor.classId, actor.id);
  const items = actor.equipment.map(({ slot, item }) => {
    const [cls, sub, inv, unique, set, limit] = db.equipped[item.id];
    if (slots) assert.ok(slots(cls, sub, inv).includes(slot.type), actor.spec + " " + slot.type);
    assert.ok(!limit || limits.quantities[limit]);
    return projection(slot.type, item.id, inv, sub, unique, set, limit);
  });
  validateGearLoadout(items, actor.id);
  return items;
}
function nativeBlock(name, source, offset, size) {
  const page = JSON.parse(readFileSync(join(plans, name + ".pages", String(offset).padStart(5, "0") + ".json")));
  assert.equal(page.source, source);
  assert.equal(page.build, "80d428d61c4efb7682dcd837cafd98c64f597a20d87bed8d6e2e9ecb75b52392");
  assert.equal(page.probe ?? "", name.endsWith(".frost-death-knight") ? "isolated-main-hand-v1" : "");
  assert.equal(page.result.variants.length, size);
  return page.result.variants;
}
async function resolve(actor, name, req, n) {
  if (native) {
    assert.equal(n.key, req.key);
    assert.equal(n.itemId, req.change.itemId);
    if (n.error) return;
    assert.equal(n.metadataVersion, 3);
    assert.equal(n.enhancements.status, "verified");
    assert.equal(n.enhancements.requiredProfessionId, 0);
    return n;
  }
  const r = (await answers.next()).value.split(" ");
  assert.ok(+r[0] === actor.id && r[1] === name && r[2] === req.key);
  if (r[3] === "fallback") return;
  assert.equal(r[3], "stats");
  const k = +r[7] === 2 ? 62 : 57;
  assert.equal(r[k], "gear");
  assert.equal(+r[k + 3], 0);
  assert.ok(r[k + 1] === "0" || r[k + 1] === "1");
  return {
    itemLevel: +r[4],
    requiredLevel: +r[5],
    itemClassId: +r[7],
    itemSubclassId: +r[8],
    inventoryType: +r[9],
    uniqueEquipped: r[k + 1] === "1",
    setId: +r[k + 2],
  };
}
function trials(base, choices, actor) {
  const fast = !native && preparedEquipment(base, choices, actor.id, auctionGearSlots, actor.equipment);
  return choices.map((item, i) => {
    try {
      const result = fast ? fast([base.length + i]) : resolveEquipment(base, [item], actor.id, auctionGearSlots);
      const final = fast ? result.loadout : result.final;
      const removed = fast ? result.removedSlots.length > 0 : result.removesEquipped;
      return { removed, sets: setState(final, actor.id, db.spells) };
    } catch (e) {
      if (
        !["unique_equipped_conflict", "two_hand_offhand_conflict", "offhand_weapon_not_supported"].includes(e.message)
      )
        throw e;
      return { error: e.message };
    }
  });
}
for (const snapshot of ["eu-20261225-0622", "us-20261225-0018"]) {
  const path = join(fixtures, snapshot);
  const market = readMarket(path);
  const catalog = catalogRestrictions(market, path, true);
  const offers = new Map([...market.realms].map(([realm, m]) => [realm, createAuctionGearDiscovery(m, budget).offers]));
  for (const actor of actors) {
    const base = owned(actor);
    const original = base && setState(base, actor.id, db.spells);
    assert.ok(!original?.pending.size);
    const slots = trialSlots(actor.classId, actor.id);
    const name = snapshot + "." + actor.spec;
    const bytes = readFileSync(join(plans, name + ".input.json"));
    const source = hash("sha256", bytes, "hex");
    const plan = JSON.parse(bytes);
    assert.equal(plan.characterLevel, 90);
    assert.equal(plan.spec, actor.spec);
    const rows = new Map(
      [...offers.keys()].map((realm) => [
        realm,
        {
          snapshot,
          realm,
          spec: actor.spec,
          ...(option ? { donor: actor.donor ?? "", metadata_only: Number(!!actor.donor) } : {}),
          lots: 0,
          fallback: 0,
          reordered: 0,
          no_profile: 0,
          unverified: 0,
          blocked: 0,
          usable: 0,
          slot_trials: 0,
          legal: 0,
          unique_conflict: 0,
          hand_conflict: 0,
          remove_offhand: 0,
          set_loss: 0,
          set_gain: 0,
        },
      ]),
    );
    const marketSets = new Map();
    const seen = new Set();
    for (let offset = 0; offset < plan.variants.length; offset += 64) {
      const block = plan.variants.slice(offset, offset + 64);
      const page = native && nativeBlock(name, source, offset, block.length);
      const choices = [],
        groups = [];
      for (const [j, req] of block.entries()) {
        assert.ok(!seen.has(req.key));
        seen.add(req.key);
        const v = await resolve(actor, name, req, page && page[j]);
        const itemId = req.change.itemId;
        const entity = catalog.get(itemId);
        const limit = Number(entity.payload.LimitCategory);
        const at = choices.length;
        let verified = false;
        if (v) {
          assert.ok(v.itemLevel > 0 && v.requiredLevel >= 0 && v.requiredLevel <= 90);
          for (const k of ["inventoryType", "itemClassId", "itemSubclassId"]) assert.equal(v[k], req[k]);
          verified =
            (!limit || !!limits.quantities[limit]) &&
            v.uniqueEquipped === !!(Number(entity.payload.Flags_0) & 0x80000) &&
            v.setId === Number(entity.payload.ItemSet) &&
            (!v.setId || !!db.spells[v.setId]?.length);
          if (verified && base) {
            for (const slot of slots(v.itemClassId, v.itemSubclassId, v.inventoryType)) {
              choices.push(
                projection(slot, itemId, v.inventoryType, v.itemSubclassId, v.uniqueEquipped, v.setId, limit),
              );
            }
            assert.ok(choices.length > at);
          }
        }
        groups.push({ req, v, verified, at, end: choices.length });
      }
      const results = base ? trials(base, choices, actor) : [];
      let output = "";
      for (const { req, v, verified, at, end } of groups) {
        const options = [];
        for (let i = at; i < end; i++) {
          const result = results[i];
          if (result.error) continue;
          const { active, pending } = result.sets;
          assert.equal(pending.size, 0);
          const loss = [...original.active].filter((id) => !active.has(id));
          const gain = [...active].filter((id) => !original.active.has(id));
          options.push([choices[i].slotType, result.removed, loss, gain]);
        }
        for (const [realm, count] of req.lots) {
          const row = rows.get(realm);
          row.lots += count;
          const found = offers.get(realm).get(req.key);
          assert.equal(found.length, count);
          const { lots, reordered } = trialLots(req.change, found, budget);
          row.reordered += reordered;
          const n = lots.length;
          if (!v) {
            row.fallback += n;
            continue;
          }
          if (!base) {
            row.no_profile += n;
            continue;
          }
          if (!verified) {
            row.unverified += n;
            continue;
          }
          if (n && v.setId) {
            if (!marketSets.has(realm)) marketSets.set(realm, new Map());
            const sets = marketSets.get(realm);
            if (!sets.has(v.setId)) sets.set(v.setId, []);
            for (let i = at; i < end; i++)
              sets
                .get(v.setId)
                .push({ item: choices[i], key: req.key, auctionId: lots[0].auctionId, copper: lots[0].buyoutCopper });
          }
          row.slot_trials += n * (end - at);
          for (let i = at; i < end; i++)
            if (results[i].error)
              row[results[i].error === "unique_equipped_conflict" ? "unique_conflict" : "hand_conflict"] += n;
          if (!options.length) {
            row.blocked += n;
            continue;
          }
          row.usable += n;
          row.legal += options.length * n;
          for (const [, remove, loss, gain] of options) {
            if (remove) row.remove_offhand += n;
            if (loss.length) row.set_loss += n;
            if (gain.length) row.set_gain += n;
          }
          if (n)
            output +=
              JSON.stringify([
                name,
                realm,
                req.key,
                req.change.itemId,
                lots.map((l) => [l.auctionId, l.buyoutCopper, l.quantity]),
                options,
                ...(actor.donor ? [{ metadataOnly: true, donor: actor.donor }] : []),
              ]) + "\n";
        }
      }
      writeSync(seed, output);
    }
    if (base) {
      const request = { name, actor, base, budget, market: marketSets, rules: db.spells, native, emit };
      const found = thresholdReceipts(request);
      receipts.push(...found);
      if (option)
        for (const row of found) {
          if (row.total && !row.retainedIds) staged += checkStagedPurchase(request, row);
        }
    }
    for (const row of rows.values()) {
      assert.equal(row.lots, row.fallback + row.reordered + row.no_profile + row.unverified + row.blocked + row.usable);
      assert.equal(row.slot_trials, row.legal + row.unique_conflict + row.hand_conflict);
      csv.push(row);
    }
  }
  console.log(snapshot, performance.now() - start);
}
closeSync(seed);
if (answers) assert.ok((await answers.next()).done);
const totals = Object.fromEntries(
  Object.keys(csv[0])
    .slice(option ? 5 : 3)
    .map((k) => [k, csv.reduce((sum, r) => sum + r[k], 0)]),
);
assert.equal(csv.length, 280);
assert.equal(totals.lots, 626566);
if (option) {
  assert.equal(totals.no_profile, 0);
  assert.ok(staged > 0);
  console.log("staged", staged);
}
writeFileSync(
  target + ".csv",
  [Object.keys(csv[0]).join(","), ...csv.map((r) => Object.values(r).join(","))].join("\n") + "\n",
);
renameSync(target + ".jsonl.tmp", target + ".jsonl");
console.log(totals, performance.now() - start, process.resourceUsage().maxRSS);

writeFileSync(target + ".sets.jsonl", receipts.map((r) => JSON.stringify(r)).join("\n") + "\n");

closeSync(stream);
renameSync(target + ".candidates.tmp", target + ".candidates.jsonl");
