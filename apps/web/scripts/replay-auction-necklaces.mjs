import {
  matchesTrinketCurve,
  verifiedType51Variant,
  scaledTrinketControl,
  scaledTrinketVariant,
} from "../lib/wow/auctionTrinketBudget.ts";
import { scaledNeckControl, scaledNeckVariant } from "../lib/wow/auctionNeckBudget.ts";
import assert from "node:assert/strict";
import { hash } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { gunzipSync } from "node:zlib";
import { pathToFileURL } from "node:url";
import { archive, readMarket, prepareRegion, prepareReferences } from "./replay-auction-region.mjs";
import { auctionApplicationToken } from "../lib/wow/auctionBrowserData.ts";
import { getAuctionItemReferences, nativeMatchesItemReference } from "../lib/wow/auctionItemReference.ts";
import { auctionVariantKey } from "../lib/wow/auctionItemVariant.ts";
import { normalizeGearCandidate } from "../lib/wow/gearCandidates.ts";
import { variantEntity } from "../lib/wow/auctionGearDiscovery.ts";

const read = (dir, name) => JSON.parse(readFileSync(join(dir, name + ".json")));
const save = (dir, name, value) =>
  writeFileSync(join(dir, name + ".json"), JSON.stringify(value), { mode: 0o600 });
export function necklaces(region, dir = archive) {
  return jewelryIds(region, dir, 2);
}
export function jewelryIds(region, dir, inventory) {
  const facts = JSON.parse(gunzipSync(readFileSync(join(dir, "classes.json.gz"))));
  assert.deepEqual(
    facts.sources,
    region.manifest.files.filter((f) => f.id).map((f) => f.sha256),
  );
  const ids = Object.entries(facts.items)
    .filter(([, [a, b]]) => a?.[0] === 4 && a[2] === inventory && b?.[0] === 4 && b[2] === inventory)
    .map(([id]) => Number(id));
  return new Set(ids);
}
export async function capture(dir, region, ids, name = "neck") {
  if (process.env.VIDARR_GILDRA_DEV === "1") {
    const { connectDev } = await import("../../../local/gildra-dev.mjs");
    await connectDev();
  }
  const token = await auctionApplicationToken();
  const known = new Map(
    read(archive, "references")
      .filter((r) => ids.has(r.offer.itemId))
      .map((r) => [r.offer.itemId, r]),
  );
  // Isolate an unavailable reference without treating failed requests as verified.
  const failed = [];
  async function captureBatch(batch) {
    try {
      const part = await getAuctionItemReferences(
        batch,
        region.manifest.region,
        token,
        new AbortController().signal,
      );
      for (const [id, ref] of part) known.set(id, ref);
    } catch (error) {
      if (error.message !== "item_reference_unavailable") throw error;
      if (batch.length === 1) {
        failed.push(batch[0]);
        return;
      }
      const mid = Math.floor(batch.length / 2);
      await captureBatch(batch.slice(0, mid));
      await captureBatch(batch.slice(mid));
    }
  }
  const missing = [...ids].filter((id) => !known.has(id));
  for (let i = 0; i < missing.length; i += 16) {
    await captureBatch(missing.slice(i, i + 16));
    if (failed.length > 8) throw Error("item_reference_service_unavailable");
  }
  if (failed.length) console.warn({ failed });
  const refs = [...ids].map((id) => known.get(id)).filter(Boolean);
  save(dir, name + ".references", refs);
  console.log({ ids: ids.size, refs: refs.length });
}

export const context = {
  slotType: "NECK",
  classId: 1,
  specId: 72,
  raceId: 1,
  faction: "ALLIANCE",
  characterLevel: 90,
  acquisition: { type: "auction", evidence: "auction" },
  season: { id: "control", patch: "12.1", expansionId: 11, activityNames: [] },
};

export function catalogRestrictions(region, dir = archive, includeBuild = false) {
  const load = (name) => JSON.parse(gunzipSync(readFileSync(join(dir, name + ".json.gz"))));
  const facts = load("classes"),
    requirements = load("requirements");
  assert.deepEqual(
    requirements.sources,
    region.manifest.files.filter((f) => f.id).map((f) => f.sha256),
  );
  assert.deepEqual(facts.sources, requirements.sources);
  assert.deepEqual(facts.versions, requirements.versions);
  const records = new Map();
  for (const [id, [first, last]] of Object.entries(facts.items)) {
    if (![first, last].some((x) => [2, 4].includes(x?.[0]))) continue;
    const [a, b] = requirements.items[id];
    if (!first || !a || JSON.stringify(first) !== JSON.stringify(last) || JSON.stringify(a) !== JSON.stringify(b))
      continue;
    assert.equal(a.length, requirements.fields.length);
    const payload = Object.fromEntries(requirements.fields.map((k, i) => [k, a[i]]));
    assert.equal(Number(payload.InventoryType), first[2]);
    records.set(Number(id), {
      externalId: Number(id),
      ...(includeBuild ? { tooltip: { blocks: [{ type: "provenance", build: requirements.versions[0] }] } } : {}),
      payload: { ...payload, ItemClass: first[0], ItemSubClass: first[1] },
    });
  }
  return records;
}

function bind(input, proof) {
  assert.equal(proof.sha256, input.sha256);
  assert.deepEqual(
    proof.variants.map((v) => [v.key, v.itemId]),
    input.variants.map((v) => [v.key, v.change.itemId]),
  );
  const map = new Map(proof.variants.map((v) => [v.key, v]));
  assert.equal(map.size, input.variants.length);
  return map;
}
export function auditNecks(
  region,
  dir = archive,
  scaled = true,
  variantCheck = scaledNeckVariant,
  catalogDir = archive,
) {
  return auditJewelry(region, {
    dir,
    catalogDir,
    scaled,
    variantCheck,
    context,
    name: "neck",
    slot: "neck",
    inventory: 2,
  });
}
export function frostMetadata(input) {
  const spec = "frost-death-knight";
  return {
    spec,
    variants: input.variants,
    sha256: hash("sha256", JSON.stringify([spec, 90, input.sha256, input.variants])),
  };
}
export function auditRings(region, dir = archive, catalogDir = archive, specId = 72) {
  return auditPairedSlot(region, dir, catalogDir, specId, "ring", "finger1", "FINGER_1", 11);
}
// Only for the native single-target PvE replay. These hosts have the
// two-piece 365043 and ilvl floor restricted to arenas, BGs and War Mode.
const distinction = new Set([219931, 219932, 219933, 245751, 245752, 245753]);
export function pveTrinketRestriction(native, catalogSet) {
  if (native.enhancements.socketCount) return "socket_unverified";
  if (!native.setId && !catalogSet) return;
  if (native.setId !== 1458 || (catalogSet && catalogSet !== native.setId) || !distinction.has(native.itemId))
    return "set_unverified";
}
export function auditTrinkets(region, dir = archive, catalogDir = archive, specId = 72, scaled = false) {
  return auditPairedSlot(region, dir, catalogDir, specId, "trinket", "trinket1", "TRINKET_1", 12, scaled);
}
function auditPairedSlot(region, dir, catalogDir, specId, name, slot, slotType, inventory, scaled = false) {
  assert.ok([72, 251].includes(specId));
  return auditJewelry(region, {
    dir,
    catalogDir,
    scaled,
    variantCheck:
      scaled === "legacy"
        ? scaledTrinketVariant
        : scaled === "service"
          ? verifiedType51Variant
          : matchesTrinketCurve,
    context: {
      ...context,
      slotType,
      specId,
      classId: specId === 251 ? 6 : 1,
      raceId: specId === 251 ? 1 : 3,
    },
    name,
    slot,
    inventory,
  });
}
function auditJewelry(region, { dir, catalogDir, scaled, variantCheck, context, name, slot, inventory }) {
  const transform = context.specId === 251 ? frostMetadata : (x) => x;
  const output = context.specId === 251 ? "frost-" + name : name;
  const ids = jewelryIds(region, catalogDir, inventory),
    input = transform(prepareRegion(region, ids, slot));
  const refs = read(dir, name + ".references");
  const proof = bind(transform(prepareReferences(refs, slot)), read(dir, output + "refs.scores"));
  const references = new Map(refs.map((r) => [r.offer.itemId, r]));
  assert.equal(references.size, refs.length);
  for (const id of references.keys()) assert.ok(ids.has(id));
  const variants = bind(input, read(dir, output + ".scores"));
  const catalog = catalogRestrictions(region, catalogDir, name !== "neck");
  const reasons = new Map(),
    candidates = new Map(),
    lots = [];
  const classify = (lot, key) =>
    classifyJewelry(lot, key, {
      variants,
      catalog,
      context,
      references,
      proof,
      scaled,
      name,
      variantCheck,
      candidates,
    });
  for (const [realm, market] of region.realms)
    for (const lot of market.offers) {
      if (!ids.has(lot.itemId)) continue;
      const key = auctionVariantKey(lot);
      if (!reasons.has(key)) reasons.set(key, classify(lot, key));
      lots.push({ realm, auction: lot.auctionId, item: lot.itemId, key, reason: reasons.get(key) });
    }
  assert.equal(reasons.size, variants.size);
  return { input, variants, candidates, lots };
}
export function counts(lots) {
  return Object.fromEntries(Object.entries(Object.groupBy(lots, (x) => x.reason)).map(([k, v]) => [k, v.length]));
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const [dir, mode = "audit"] = process.argv.slice(2);
  assert.ok(dir, "provide a replay output directory");
  const region = readMarket(),
    ids = necklaces(region);
  if (mode === "prepare") {
    const refs = read(dir, "neck.references"),
      actor = prepareRegion(region, ids);
    save(dir, "neck.input", actor);
    save(dir, "neckrefs.input", prepareReferences(refs));
  } else if (mode === "capture") {
    try {
      await capture(dir, region, ids);
    } catch (e) {
      console.error(e.message);
      process.exitCode = 1;
    }
    if (process.env.VIDARR_GILDRA_DEV === "1") process.exit(process.exitCode ?? 0);
  } else if (mode === "audit") {
    const { lots, candidates, variants } = auditNecks(region, dir);
    console.log(counts(lots), candidates.size, variants.size);
    save(dir, "neck.lots", lots);
  } else throw new Error("unknown mode");
}

export function classifyJewelry(
  lot,
  key,
  { variants, catalog, context, references, proof, scaled, name, variantCheck, candidates },
) {
  const native = variants.get(key),
    entity = catalog.get(lot.itemId);
  if (!entity) return "catalog_unverified";
  if (!native || native.error || native.itemLevel <= 0 || native.itemLevel > 1000) return "variant_unverified";
  const candidate = normalizeGearCandidate(
    variantEntity(entity, lot, native.requiredLevel, native.itemLevel),
    context,
  );
  if (!candidate.eligible) return candidate.rejectionReasons[0];
  if (
    candidate.itemClassId !== native.itemClassId ||
    candidate.itemSubclassId !== native.itemSubclassId ||
    candidate.inventoryType !== native.inventoryType
  )
    return "catalog_mismatch";
  if (candidate.constraints.limitCategoryId && !candidate.constraints.limitQuantity) return "limit_unverified";
  const ref = references.get(lot.itemId);
  if (!ref) return "reference_missing";
  const control = proof.get(auctionVariantKey(ref.offer));
  if (
    !nativeMatchesItemReference(ref, control) &&
    !(
      scaled &&
      (name === "trinket" ? scaledTrinketControl : scaledNeckControl)(
        ref,
        control,
        "SimulationCraft 1210-01 · 18428cd",
      ) &&
      variantCheck(lot, native)
    )
  )
    return "reference_mismatch";
  if (!native.requiredLevel && ref.requiredLevel) return "level_unverified";
  if (
    native.metadataVersion !== 3 ||
    native.enhancements.status !== "verified" ||
    native.enhancements.requiredProfessionId
  )
    return "enhancements_unverified";
  if (name !== "trinket" && !native.nativeNoItemEffects) return "effects_unverified";
  if (name === "trinket") {
    const restriction = pveTrinketRestriction(native, candidate.constraints.setId);
    if (restriction) return restriction;
  }
  candidate.constraints.uniqueEquipped ||= native.uniqueEquipped;
  candidate.constraints.setId = native.setId || candidate.constraints.setId;
  candidate.itemLevel = native.itemLevel;
  candidate.quality = native.quality;
  candidates.set(key, candidate);
  return native.nativeNoItemEffects ? "admitted" : "native_effect_pending";
}
