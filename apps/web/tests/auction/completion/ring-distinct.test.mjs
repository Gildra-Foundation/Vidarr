import { test } from "node:test";
import assert from "node:assert/strict";
import { ringPurchaseIdentity } from "../../../lib/wow/auctionGearRingMirrors.ts";
import { marketDpsShortlist } from "../../../lib/wow/auctionGearMarketFinal.ts";
const engine = "SimulationCraft 1210-01 · 18428cd";
const slots = ["FINGER_1", "FINGER_2"];
function run(pairs, { empty = false, spec = 72, mutate = () => {}, edit = () => {} } = {}) {
  const byId = new Map();
  const rows = pairs.map(([a, b], i) => {
    const entries = [a, b].flatMap((lot, j) => {
      if (!lot) return [];
      const slotType = slots[j],
        variantKey = "auction:" + lot;
      const id = [lot, slotType, variantKey].join(":");
      const resolution = {
        engine,
        metadataVersion: 3,
        appliedStatsV1: Array(46).fill(0),
        nativeNoItemEffects: true,
        enhancements: {
          status: "verified",
          socketCount: 1,
          socketColors: [14, 0, 0],
          socketBonusId: 0,
          requiredProfessionId: 0,
        },
      };
      const option = {
        id,
        auctionId: lot,
        variantKey,
        quantity: 1,
        costCopper: 100,
        candidate: {
          slotType,
          inventoryType: 11,
          itemClassId: 4,
          itemSubclassId: 0,
          itemId: lot,
          constraints: {},
          variants: [{ key: variantKey, itemLevel: 200, bonusIds: [], resolution }],
        },
      };
      mutate(option, resolution);
      byId.set(id, option);
      return [{ id, slotType, variantKey, enchantId: 0, gemIds: [0] }];
    });
    const configuration = {
      key: String(i),
      slots: entries,
      consumables: [],
      itemsCopper: 100 * entries.length,
      totalCopper: 100 * entries.length,
      status: "priced",
    };
    edit(configuration);
    return { configuration, optionIds: entries.map((e) => e.id), simulation: { engine, dps: 1000 - i } };
  });
  const shortlist = marketDpsShortlist(ringPurchaseIdentity(byId, engine, spec, empty));
  for (const r of rows) shortlist.offer(r.configuration, () => r, r.simulation);
  return shortlist.best.map((r) => Number(r.configuration.key));
}
test("a mirrored purchase frees a finalist place while singles keep the untouched ring", () => {
  assert.deepEqual(
    run([
      [1, 2],
      [2, 1],
      [3, 4],
      [5, 6],
      [7, 8],
      [9, 10],
    ]),
    [0, 2, 3, 4, 5],
  );
  assert.deepEqual(
    run([
      [1, 0],
      [0, 1],
    ]),
    [0, 1],
  );
  assert.deepEqual(
    run(
      [
        [1, 0],
        [0, 1],
      ],
      { empty: true },
    ),
    [0],
  );
});
test("no mirror inference across gems, enchants, item effects, unsupported specs or inconsistent inventory", () => {
  for (const policy of [
    { spec: 251 },
    { edit: (c) => (c.slots[0].gemIds[0] = 240900) },
    { edit: (c) => (c.slots[0].enchantId = 7967) },
    { edit: (c) => (c.ownedChanges = [{ slotType: "HEAD" }]) },
    { mutate: (o, r) => (r.nativeNoItemEffects = false) },
    {
      mutate: (o) => {
        if (o.candidate.slotType === slots[1]) o.quantity = 2;
      },
    },
    { mutate: (o, r) => (r.engine = "SimulationCraft other") },
  ])
    assert.deepEqual(
      run(
        [
          [1, 2],
          [2, 1],
        ],
        policy,
      ),
      [0, 1],
    );
});
