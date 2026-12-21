import assert from "node:assert/strict";
import {
  journalPairs,
  publishedJournalLoot,
} from "../lib/wow/gearFarm/journal.ts";
import { farmSourceCoverageComplete } from "../lib/wow/gearFarm/rewards.ts";

// JournalInstance → JournalEncounter → JournalEncounterItem in build 70391.
// Mutating any one link must prevent the item from reaching the simulation.
const instance = { id: 1299, encounters: [{ id: 2655 }] };
const boss = {
  id: 2655,
  name: "Emberdawn",
  instance: { id: 1299 },
  items: [{ id: 46000, item: { id: 251077 } }],
};
const season = {
  instances: new Map([[1299, instance]]),
  items: new Map([
    [251077, { sources: [{ instanceId: 1299, encounterId: 2655 }] }],
  ]),
};
const [pair] = journalPairs(instance, boss, season);
assert.deepEqual(pair, {
  itemId: 251077,
  encounterId: 2655,
  encounterName: "Emberdawn",
  difficultyMask: -1,
});
assert.equal(
  farmSourceCoverageComplete(instance.id, [
    { ...pair, entity: { externalId: pair.itemId } },
  ]),
  false,
);
for (const mutate of [
  (b) => b.id++,
  (b) => b.instance.id++,
  (b) => b.items[0].id++,
  (b) => b.items[0].item.id++,
  (b) => (b.name = ""),
  (b) => (b.items = Array(121).fill(b.items[0])),
]) {
  const other = structuredClone(boss);
  mutate(other);
  assert.deepEqual(journalPairs(instance, other, season), []);
}
for (const mutate of [
  (s) => s.items.clear(),
  (s) => s.instances.clear(),
  (s) => s.items.get(251077).sources[0].encounterId++,
  (s) => s.items.get(251077).sources[0].instanceId++,
]) {
  const other = structuredClone(season);
  mutate(other);
  assert.deepEqual(journalPairs(instance, boss, other), []);
}
const signal = AbortSignal.timeout(1000);
for (const [name, region, token] of [
  ["Unknown", "eu", "test"],
  ["Windrunner Spire", "other", "test"],
  ["Windrunner Spire", "eu", ""],
]) {
  assert.equal(
    await publishedJournalLoot(name, "en", region, token, signal),
    undefined,
  );
}
console.log(
  "PASS journal IDs, item and boss mutations, seasonal mismatch, partial coverage and region bounds",
);
