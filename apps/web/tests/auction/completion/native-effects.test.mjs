import assert from "node:assert/strict";
import { test } from "node:test";
import { nativeEffectStatus } from "../../../lib/wow/auctionNativeEffects.ts";
import { auctionVariantKey, resolvedAuctionVariant } from "../../../lib/wow/auctionItemVariant.ts";
import { auctionGearCoverageReasons } from "../../../lib/wow/auctionGearCoverage.ts";
import { harness, offer, market } from "../reliability/market-harness.mjs";

const engine = "SimulationCraft 1210-01 · 18428cd";
const effect = (spellId, trigger = 1) => ({ spellId, trigger, group: 0, cooldownMs: -1, groupCooldownMs: -1 });
const driver = (spellId, kind = 0, source = 0) => ({ spellId, kind, source, triggerSpellId: 0 });
const trace = (spells, handlers) => ({ nativeItemEffectsV1: { spells, handlers } });
test("handlers must match every declared item effect with multiplicity and activation", () => {
  const status = (spells, handlers) => nativeEffectStatus(trace(spells, handlers), engine);
  assert.equal(status([effect(42, 0)], [driver(42, 1)]), "registered");
  assert.equal(status([effect(42)], [driver(42, 1)]), "unmatched");
  assert.equal(status([effect(42)], [driver(42, 0, 1)]), "unmatched");
  assert.equal(status([effect(42), effect(42)], [driver(42)]), "missing");
  assert.equal(status([effect(42)], []), "missing");
  assert.equal(status([effect(42)], [driver(42), driver(43)]), "unmatched");
  assert.equal(status([effect(226221, 5)], []), "unmatched");
  assert.equal(status([effect(463108)], [driver(454559)]), "registered");
  assert.equal(status([effect(463108)], [driver(454559, 0, 1)]), "unmatched");
  assert.equal(status([effect(463108, 0)], [driver(454559, 1)]), "unmatched");
  assert.equal(status([effect(463108)], [driver(454785)]), "unmatched");
  assert.equal(status([effect(1244254)], [driver(1244253)]), "registered");
  assert.equal(status([effect(1244254, 0)], [driver(1244253, 1)]), "unmatched");
  assert.equal(nativeEffectStatus(trace([effect(42)], [driver(42)]), "another build"), "unknown");
  assert.equal(nativeEffectStatus({ nativeNoItemEffects: true, ...trace([], []) }, engine), "unknown");
});

test("incomplete effects keep lots in the search but prevent full coverage until sold", async () => {
  const h = await harness(),
    api = h.discovery;
  const d = api.createAuctionGearDiscovery(market([offer(), offer(1, 2)]), 1000);
  for (let i = 0; i < 5 && !api.auctionGearDiscoveryComplete(d); i++)
    await api.advanceAuctionGearDiscovery(d, h.discoveryInput);
  const key = auctionVariantKey(offer());
  const candidates = d.candidates.get(key);
  assert.ok(candidates.length);
  const variant = resolvedAuctionVariant(
    offer(),
    {
      key,
      itemId: offer().itemId,
      itemLevel: 100,
      requiredLevel: 1,
      metadataVersion: 3,
      enhancements: {
        status: "verified",
        socketCount: 0,
        socketColors: [0, 0, 0],
        socketBonusId: 0,
        requiredProfessionId: 0,
        requiredProfessionRank: 0,
      },
      stats: {},
      ...trace([effect(42)], []),
    },
    engine,
  );
  for (const c of candidates) c.variants = [variant];
  const result = api.auctionGearDiscoveryCoverage(d);
  assert.equal(result.dataComplete, false);
  assert.equal(result.discoveryComplete, true);
  assert.equal(result.lots.matched, 2);
  assert.equal(result.effectCoverageGaps, 2);
  assert.equal(result.balanced, true);
  for (const lang of ["en", "ru"])
    assert.equal(auctionGearCoverageReasons(result, false, lang)[0].key, "effectCoverageGaps");
  const weapon = resolvedAuctionVariant(
    offer(),
    {
      key,
      itemId: offer().itemId,
      itemClassId: 2,
      itemLevel: 1,
      requiredLevel: 1,
      metadataVersion: 3,
      stats: {},
      enhancements: variant.resolution.enhancements,
      nativeNoItemEffects: true,
    },
    engine,
  );
  // A later reference tooltip does not fill the missing native damage.
  weapon.resolution.weapon = { minDamage: 0, maxDamage: 1, dps: 0.25, speedSeconds: 2 };
  for (const c of candidates) c.variants = [weapon];
  const missing = api.auctionGearDiscoveryCoverage(d);
  assert.equal(missing.weaponCoverageGaps, 2);
  assert.equal(missing.effectCoverageGaps, undefined);
  assert.equal(missing.dataComplete, false);
  for (const lang of ["en", "ru"])
    assert.equal(auctionGearCoverageReasons(missing, false, lang)[0].key, "weaponCoverageGaps");
  api.refreshAuctionGearDiscovery(d, market([]));
  assert.equal(api.auctionGearDiscoveryCoverage(d).dataComplete, true);
});

test("rounded zero weapon damage requires a positive sub-half combat budget", () => {
  const weapon = { minDamage: 0, maxDamage: 0, dps: 0, speedSeconds: 1.8, combatDps: 0.20182 };
  const variant = (patch) =>
    resolvedAuctionVariant(
      offer(),
      {
        key: auctionVariantKey(offer()),
        itemId: offer().itemId,
        itemClassId: 2,
        itemLevel: 1,
        requiredLevel: 25,
        metadataVersion: 3,
        stats: {},
        enhancements: {
          status: "verified",
          socketCount: 0,
          socketColors: [0, 0, 0],
          socketBonusId: 0,
          requiredProfessionId: 0,
          requiredProfessionRank: 0,
        },
        nativeNoItemEffects: true,
        weapon: { ...weapon, ...patch },
      },
      engine,
    ).resolution;
  assert.deepEqual(variant({}).weapon, weapon);
  assert.equal(variant({}).nativeWeaponMissing, undefined);
  for (const patch of [
    { maxDamage: undefined },
    { minDamage: null },
    { combatDps: undefined },
    { combatDps: 0 },
    { combatDps: 0.25, speedSeconds: 2 },
    { dps: 1 },
  ])
    assert.equal(variant(patch).nativeWeaponMissing, true);
});
