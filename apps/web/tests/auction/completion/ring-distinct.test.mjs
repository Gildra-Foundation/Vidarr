import { test } from "node:test";
import assert from "node:assert/strict";
import { ringPurchaseIdentity } from "../../../lib/wow/auctionGearRingMirrors.ts";
import { marketDpsShortlist } from "../../../lib/wow/auctionGearMarketFinal.ts";
const engine = "SimulationCraft 1210-01 · 18428cd";
const slots = ["FINGER_1", "FINGER_2"];
function prepare(pairs, { score = (i) => ({ dps: 1000 - i }), mutate = () => {}, edit = () => {} } = {}) {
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
    return { configuration, optionIds: entries.map((e) => e.id), simulation: { engine, ...score(i) } };
  });
  return { byId, rows };
}
function run(pairs, policy = {}) {
  const { byId, rows } = prepare(pairs, policy);
  const { empty = false, spec = 72, level } = policy;
  const shortlist = marketDpsShortlist(ringPurchaseIdentity(byId, engine, spec, empty, level));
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
test("measured swaps preserve host-bound direct ratings, supplies and engine evidence", () => {
  const pairs = [
    [1, 2],
    [2, 1],
  ];
  const score = () => ({ iterations: 100, dps: 1000, dpsError: 5 });
  function edit(c) {
    const host = c.slots.find((s) => s.variantKey === "auction:1");
    host.gemIds = [115803];
    host.enchantId = 8020;
    c.consumables = [
      ["gem", 115803],
      ["enchant", 244010],
    ].map(([kind, itemId]) => ({ kind, itemId, quantity: 1, quotedCopper: 5, missingQuantity: 0 }));
    c.totalCopper += 10;
  }
  for (const spec of [72, 251]) {
    const policy = { spec, level: 90, score, edit };
    assert.deepEqual(run(pairs, policy), [0]);
    for (const change of [
      { level: 89 },
      { spec: 250 },
      { score: (i) => ({ ...score(), dpsError: 5 + i }) },
      { score: () => ({ ...score(), simcModelWarningV1: true }) },
      ...[
        (c) => c.consumables[0].quantity++,
        (c) => (c.consumables[1].itemId = 172359),
        (c) => (c.slots.reverse().find((s) => s.enchantId).enchantId = 6167),
        (c) => {
          if (c.key === "1") {
            c.slots[0].gemIds = [115803];
            c.slots[1].gemIds = [0];
          }
        },
      ].map((change) => ({
        edit(c) {
          edit(c);
          change(c);
        },
      })),
    ])
      assert.deepEqual(run(pairs, { ...policy, ...change }), [0, 1]);
  }
});
import { refineEnhancementLeaders } from "../../../lib/wow/auctionEnhancementLeaders.ts";
test("a cheaper control reintroduced at 750 iterations cannot displace a distinct confirmation", async () => {
  for (const specId of [72, 251]) {
    for (const shift of [0, 1]) {
      const { byId, rows } = prepare([
        [1, 2],
        [2, 1],
        [3, 4],
        [5, 6],
        [7, 8],
        [9, 10],
      ]);
      const [a] = rows;
      const control = structuredClone(a.configuration);
      a.configuration.previewAlternatives = [control];
      a.configuration.key = "premium";
      a.configuration.slots[0].gemIds = [115803];
      a.configuration.consumables.push({
        kind: "gem",
        itemId: 115803,
        quantity: 1,
        quotedCopper: 5,
        missingQuantity: 0,
      });
      a.configuration.totalCopper += 5;
      const calls = [];
      const context = {
        profileFingerprint: "p",
        market: { id: "m", sourceUpdatedAt: new Date().toISOString() },
        input: { budgetCopper: 500 },
        specId,
        character: { level: 90 },
        async simulate(picks, signal, owned, mode) {
          const id = picks[0]?.auctionId;
          if (mode === "confirm" && id) calls.push(id);
          const dps = !id ? 1000 : picks[0].customization.gemIds ? 1020 : id === 2 ? 1200 - shift : 1201 - id;
          return { engine, confidence: 95, iterations: mode === "confirm" ? 2000 : 750, dps, dpsError: 5 };
        },
      };
      await refineEnhancementLeaders(
        { market: "m", profile: "p", stage: { recommendations: rows } },
        context,
        [...byId.values()],
        new AbortController().signal,
        true,
      );
      assert.deepEqual(calls, shift ? [1, 2, 3, 5, 7] : [1, 3, 5, 7, 9]);
    }
  }
});
