import { hash } from "node:crypto";
import { pairedReceipts } from "./replay-auction-rings.mjs";
import { resolveEquipment } from "../lib/wow/gearCompatibility.ts";
import { candidateLoadoutItem } from "../lib/wow/gearSimulation.ts";
import assert from "node:assert/strict";
import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { archive, readMarket, prepareRegion, prepareReferences } from "./replay-auction-region.mjs";
import { auditTrinkets, counts, capture, jewelryIds, frostMetadata } from "./replay-auction-necklaces.mjs";

export async function prepareTrinkets(region, dir, refresh) {
  const ids = jewelryIds(region, archive, 12);
  if (refresh) await capture(dir, region, ids, "trinket");
  const refs = JSON.parse(readFileSync(join(dir, "trinket.references.json")));
  for (const [suffix, request] of [
    ["", prepareRegion(region, ids, "trinket1")],
    ["refs", prepareReferences(refs, "trinket1")],
  ]) {
    for (const [prefix, data] of [
      ["", request],
      ["frost-", frostMetadata(request)],
    ])
      writeFileSync(join(dir, prefix + "trinket" + suffix + ".input.json"), JSON.stringify(data), { mode: 0o600 });
  }
}
const slots = ["TRINKET_1", "TRINKET_2"];
const worn = [270175, 270173].map((itemId, i) => ({
  slotType: slots[i],
  itemId,
  inventoryType: 12,
  itemSubclassId: 0,
  uniqueEquipped: true,
}));
// Single-target replay has no loss-of-control or movement events. The
// medallion remains a use item, never a generic effect-free substitute.
function inactiveMedallion(row, v) {
  return (
    v.setId === 1458 &&
    [219931, 245751].includes(v.itemId) &&
    row.empty === false &&
    row.baseDriversOnly === true &&
    Array.isArray(row.found) &&
    row.found.length === 0 &&
    JSON.stringify(row.expected) === '[["use",336126]]'
  );
}
// Only the audited single-target replay supplies this paired measurement.
// Keep the item effectful for all other planners and stat-only caches.
function inactiveTarot(row, v) {
  return (
    v.itemId === 128978 &&
    v.setId === 0 &&
    row.empty === false &&
    row.baseDriversOnly === true &&
    Array.isArray(row.found) &&
    row.found.length === 0 &&
    JSON.stringify(row.expected) === '[["other",226221]]' &&
    Array.isArray(row.tarotControl) &&
    row.tarotControl.length === 2 &&
    row.tarotControl.every(
      (s) =>
        s?.n === 100 &&
        s.seed === 34001 &&
        Number.isFinite(s.dps) &&
        s.dps > 0 &&
        Number.isFinite(s.se) &&
        s.se >= 0,
    )
  );
}
export function effectStatus(row, v) {
  if (
    !row ||
    row.error ||
    row.itemId !== v.itemId ||
    row.level !== v.itemLevel ||
    row.empty !== !!v.nativeNoItemEffects
  )
    return "probe_mismatch";
  if (inactiveMedallion(row, v) || inactiveTarot(row, v)) return "admitted";
  if (
    row.baseDriversOnly !== true ||
    !Array.isArray(row.expected) ||
    !Array.isArray(row.found) ||
    (row.expected.length === 0) !== row.empty ||
    JSON.stringify(row.expected) !== JSON.stringify(row.found) ||
    row.found.some(([type, id]) => !["equip", "use"].includes(type) || !Number.isSafeInteger(id) || id <= 0)
  )
    return "driver_unverified";
  return "admitted";
}
export function trinketPlan(region, dir, spec, catalogDir = archive, gold = 1250, scaled = false) {
  const model = auditTrinkets(region, dir, catalogDir, spec, scaled);
  const effects = JSON.parse(readFileSync(join(dir, "trinkets-" + spec + ".effects.json")));
  assert.equal(effects.spec, spec);
  assert.equal(effects.itemNames, "dbc");
  assert.equal(
    effects.profile,
    spec === 72
      ? "e872cca507063e3d63b84e522688b4ad44b2f7f7664e50e3f5553cf3f858088c"
      : "e4b1548df5fe2a13aaa6be8bcfa12694870f360e612655db373e8f047e566e1a",
  );
  assert.equal(effects.revision, "18428cd");
  assert.equal(effects.sha256, model.input.sha256);
  assert.deepEqual(
    effects.rows.map((x) => x.key),
    model.input.variants.map((x) => x.key),
  );
  const proof = new Map(effects.rows.map((r) => [r.key, r]));
  for (const lot of model.lots)
    if (model.candidates.has(lot.key)) lot.reason = effectStatus(proof.get(lot.key), model.variants.get(lot.key));
  const markets = [...region.realms.keys()].map((realm) =>
    pairedReceipts(region, model, realm, gold, spec, worn, slots),
  );
  const keys = [...new Set(["+", ...markets.flatMap((m) => m.rows.map((r) => r.key))])].sort();
  const hosts = new Set(keys.flatMap((k) => k.split("+")));
  // Keep the original EU control where available. On a new snapshot
  // select the first verified ilvl 23 variant independently of market price.
  const admitted = new Set(model.lots.filter((l) => l.reason === "admitted").map((l) => l.key));
  const prior = [
    [118601, "auction:d66acbafb484d6fd06f478c0c61c3a70"],
    [118603, "auction:69ff6c9aa84138dcf1961882bad85a34"],
  ].map(([itemId, preferred]) => {
    const choices = [...admitted]
      .filter((key) => {
        const row = model.variants.get(key);
        return row.itemId === itemId && row.itemLevel === 23;
      })
      .sort();
    assert.ok(choices.length, "missing controlled trinket " + itemId);
    return choices.includes(preferred) ? preferred : choices[0];
  });
  for (const key of prior) hosts.add(key);
  const variants = model.input.variants
    .filter((v) => hosts.has(v.key))
    .map((v) => ({
      ...v,
      level: proof.get(v.key).level,
      setId: model.variants.get(v.key).setId,
      drivers: proof.get(v.key).found,
      ...(inactiveMedallion(proof.get(v.key), model.variants.get(v.key)) ? { inactiveUse: 336126 } : {}),
      ...(inactiveTarot(proof.get(v.key), model.variants.get(v.key)) ? { inactiveUse: 226221 } : {}),
    }));
  const data = { source: model.input.sha256, spec, profile: effects.profile, worn, variants, keys };
  const piece = (key, i) => ({ ...candidateLoadoutItem(model.candidates.get(key)), slotType: slots[i] });
  const retained = prior.map(piece);
  const extra = new Set([prior.join("+")]);
  for (const market of markets) {
    const unique = new Map();
    for (const row of market.rows) {
      if (row.keys.some((key, i) => key === prior[i])) continue;
      resolveEquipment(
        retained,
        row.keys.flatMap((k, i) => (k ? [piece(k, i)] : [])),
        spec,
        slots,
      );
      const combat = row.keys.map((k, i) => k || prior[i]).join("+");
      assert.ok(!unique.has(combat));
      unique.set(combat, { ...row, combat });
      extra.add(combat);
    }
    market.upgrades = [...unique.values()];
  }
  for (const key of keys) extra.delete(key);
  return {
    prior: prior.join("+"),
    extra: [...extra].sort(),
    markets,
    lots: model.lots,
    input: { ...data, sha256: hash("sha256", JSON.stringify(data)) },
  };
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const region = readMarket(),
    mode = process.argv[2],
    dir = process.env.GILDRA_REGION_REPLAY;
  if (mode === "plan") {
    for (const spec of [72, 251]) {
      const { markets, lots, input, extra } = trinketPlan(
        region,
        dir,
        spec,
        archive,
        1250,
        process.env.GILDRA_SCALED_TRINKETS === "legacy" ? "legacy" : process.env.GILDRA_SCALED_TRINKETS === "1",
      );
      console.log(spec, counts(lots), input.variants.length, input.keys.length, extra.length);
      writeFileSync(join(dir, "trinkets-" + spec + ".retained.json"), JSON.stringify(extra));
      console.table(markets.map(({ rows, offers, upgrades, ...m }) => ({ ...m, configs: rows.length })));
      const file = join(dir, "trinkets-" + spec + ".input.json");
      writeFileSync(file, JSON.stringify(input), { mode: 0o600 });
    }
  } else {
    assert.ok(["prepare", "capture"].includes(mode));
    await prepareTrinkets(region, dir, mode === "capture");
    if (mode === "capture") process.exit(0);
  }
}
