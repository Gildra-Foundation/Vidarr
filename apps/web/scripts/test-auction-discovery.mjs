import { scaledTrinketControl, scaledTrinketVariant } from "../lib/wow/auctionTrinketBudget.ts";
import { scaledNeckControl, scaledNeckVariant } from "../lib/wow/auctionNeckBudget.ts";
import { professionEligibility } from "../lib/wow/characterProfessions.ts";
import { auctionDamageScope } from "../lib/wow/auctionDamage.ts";
import { conflictsWithRetailBuild } from "../lib/wow/gear/retailTalents.ts";
import { saveReplay } from "../lib/wow/gear/rotationReplay.ts";
import { auctionGearResults, recommendedAuctionGearResult } from "../lib/wow/auctionGearResult.ts";
import { snapshotLoadout } from "../lib/wow/snapshotLoadout.ts";
import { gearPolicyCompiler } from "../lib/wow/gearSimulation.ts";
import { parseAuctionGearEnhancementMode } from "../lib/wow/auctionGearEnhancementMode.ts";
import { auctionEnhancementCatalogInfo } from "../lib/wow/auctionEnhancementCatalog.ts";
import { createAuctionGearDiagnostics, logAuctionGearDiagnostics } from "../lib/wow/auctionGearDiagnostics.ts";
import { parseAuctionGearEncounter, parseAuctionGearCompareScenarios } from "../lib/wow/auctionGearScenarios.ts";
import { evaluateAuctionGearScenarios } from "../lib/wow/auctionGearScenarioExecution.ts";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";
import { stripTypeScriptTypes } from "node:module";
import vm from "node:vm";
import { auctionGearVariantSelectionKey } from "../lib/wow/auctionGearExclusions.ts";
import * as planner from "../lib/wow/auctionGearPlanner.ts";
import * as searchStore from "../lib/wow/auctionGearSearchStore.ts";
import { auctionGearMechanicalCache, auctionGearMechanicalKey, createAuctionGearMechanicalCache } from "../lib/wow/auctionGearMechanicalCache.ts";
import { auctionSummarySlotMatch } from "../lib/wow/gearCompatibility.ts";
import { normalizeGearCandidate, catalogLoadoutItem, gearSlotCategoryPaths } from "../lib/wow/gearCandidates.ts";
import { auctionVariantKey, resolvedAuctionVariant, validAuctionWeapon } from "../lib/wow/auctionItemVariant.ts";
import { supportedAuctionModifiers } from "../lib/wow/gearItemModifiers.ts";
import { gearMarketIndex, gearNumbers } from "../lib/wow/auctionGearCore.ts";
import { assertFreshMarket } from "../lib/wow/auctionMarket.ts";
import { auctionGearProfileFingerprint } from "../lib/wow/auctionGearFingerprint.ts";
import { equippedAuctionReferences, nativeMatchesItemReference, AUCTION_ITEM_REFERENCE_TTL_MS } from "../lib/wow/auctionItemReference.ts";
import { nativeGearSimulationMeasurement } from "../lib/wow/gearSimulation.ts";

// All item data and measurements below are synthetic offline guard cases.
// Execute unchanged discovery/runner code with fixed transport dependencies;
// no credentials, Blizzard requests, database or native worker are involved.
const strip = source => stripTypeScriptTypes(source, { mode: "strip" })
  .replace(/^import .*;\s*$/gm, "").replace(/^export /gm, "");
let fixture, batches, nativeCalls;
let contextGate = null;
let contextStarts = [];
let mediaGate = null;
let mediaStarts = 0;
let currentEngine = "SimulationCraft offline-discovery-test";
const engine = "SimulationCraft offline-discovery-test";
const record = (id, { compatible = true, slot = "Wrist" } = {}) => ({ id: `synthetic-${id}`, externalId: id,
  type: "item", slug: `synthetic-${id}`, name: `Synthetic item ${id}`, iconUrl: "https://example.invalid/synthetic.jpg",
  highlights: [{ key: "inventory_type", value: slot }], itemLevel: 100,
  payload: { ItemLevel: 100, ExpansionID: 11 }, tooltip: { blocks: [{ type: "item_registry", class_id: 4,
    subclass_id: compatible ? 4 : 1, inventory_type: slot === "Head" ? 1 : 9 }] } });
const offer = (id, bonus = 1, price = 10, auctionId = id * 1000 + bonus) => ({ auctionId, itemId: id,
  quantity: 1, buyoutCopper: price, contextId: 13, bonusIds: [bonus], modifiers: [] });
const market = offers => ({ id: createHash("sha256").update(JSON.stringify(offers)).digest("hex"), region: "eu",
  connectedRealmId: 1, sourceUpdatedAt: new Date().toISOString(), fetchedAt: new Date().toISOString(), offers });
const character = { id: 1, level: 81, playableClass: { id: 1 }, playableRace: { id: 1 }, faction: { type: "ALLIANCE" },
  region: "eu", realm: { name: "Synthetic", slug: "synthetic" } };
const armory = { activeSpecializationId: 72, equipment: { equipped_items: [{ item: { id: 999999 }, slot: { type: "WRIST" }, name: "Synthetic baseline" }] } };
const lookupGearRecords = async (ids, _locale, itemClass, maxRequiredLevel, _signal, _cache, { cachedOnly = false } = {}) => {
  if (cachedOnly) return []; // This fixture models cold transport, with no raw-fact cache.
  assert.equal(maxRequiredLevel, undefined, "Do not filter actual auction variants using catalog base required level");
  assert(ids.length <= 800, "Discovery summaries stay bounded; repository pages remain limited to 100 IDs");
  batches.catalog++;
  return fixture.records.filter(record => ids.includes(record.externalId) && (itemClass === undefined || record.tooltip?.blocks?.some(block => block.type === "item_registry" && block.class_id === itemClass)));
};
const gearEntityDetails = async records => {
  assert(records.length <= 8, "Expensive entity details must be batched");
  batches.details++;
  return records;
};
const getAuctionItemReferences = async ids => new Map(ids.map(id => [id, { offer: offer(id), requiredLevel: 1, itemLevel: 100, stats: [] }]));
const resolveAuctionVariants = async ({ offers }) => {
  assert(offers.length <= 16, "At most eight exact variants and eight control references per work batch");
  batches.variants++;
  for (const { offer } of offers) batches.keys.add(auctionVariantKey(offer));
  return { engine: currentEngine, variants: new Map(offers.map(({ offer }) => [auctionVariantKey(offer), {
    key: auctionVariantKey(offer), itemId: offer.itemId, itemLevel: 100, requiredLevel: 1, inventoryType: 9,
    itemClassId: 4, itemSubclassId: 4, quality: 3, uniqueEquipped: false, setId: 0, stats: {},
    ...(fixture.reject?.has(auctionVariantKey(offer)) ? { error: "synthetic_unresolved_variant" } : {}),
  }])) };
};
const discoverySource = await readFile(new URL("../lib/wow/auctionGearDiscovery.ts", import.meta.url), "utf8");
const discovery = new vm.Script(strip(discoverySource) + "\n;({createAuctionGearDiscovery,advanceAuctionGearDiscovery,refreshAuctionGearDiscovery,auctionGearDiscoveryComplete,auctionGearDiscoveryOptions,auctionGearDiscoveryCoverage})")
  .runInNewContext({ parseAuctionGearEnhancementMode, auctionEnhancementCatalogInfo, createAuctionGearDiagnostics, logAuctionGearDiagnostics, parseAuctionGearEncounter, parseAuctionGearCompareScenarios, evaluateAuctionGearScenarios, Map, Set, Object, Number, JSON, auctionSummarySlotMatch, normalizeGearCandidate, auctionVariantKey, resolvedAuctionVariant,
    scaledNeckControl, scaledNeckVariant, scaledTrinketControl, scaledTrinketVariant, professionEligibility,
    gearMarketIndex, gearNumbers, supportedAuctionModifiers, equippedAuctionReferences, nativeMatchesItemReference, AUCTION_ITEM_REFERENCE_TTL_MS, Date, lookupGearRecords, gearEntityDetails, getAuctionItemReferences, resolveAuctionVariants });
const runnerSource = await readFile(new URL("../lib/wow/auctionGearRunner.ts", import.meta.url), "utf8");
const runner = new vm.Script(strip(runnerSource) + "\n;({startAuctionGearSearchFromSnapshot,continueAuctionGearSearch,verifyAuctionGearSearch,assembleAuctionGearSearch,selectedAuctionGearAssemblyOptions,snapshotAuctionGearContext,restoreAuctionGearContext})")
  .runInNewContext({ conflictsWithRetailBuild, saveReplay, auctionGearResults, recommendedAuctionGearResult, snapshotLoadout, gearPolicyCompiler, parseAuctionGearEnhancementMode, auctionEnhancementCatalogInfo, createAuctionGearDiagnostics, logAuctionGearDiagnostics, parseAuctionGearEncounter, parseAuctionGearCompareScenarios, evaluateAuctionGearScenarios, createHash, Date, Map, Set, Object, Number, JSON, AbortSignal, process, ...planner, ...searchStore, ...discovery, auctionGearProfileFingerprint, nativeGearSimulationMeasurement, validAuctionWeapon, auctionGearMechanicalCache, auctionGearMechanicalKey, resolveAuctionVariants, auctionGearVariantSelectionKey,
    auctionDamageScope, talentSpecThemes: [{ classId: 1, specId: 72, role: "melee", slug: "fury-warrior" }],
    getCharacterAuctionMarket: async () => { contextStarts.push("market"); if (contextGate) await contextGate; return fixture.market; },
    getBattleNetSimulationSnapshot: async () => armory,
    getAuctionEquippedPresentation: async () => { contextStarts.push("presentation"); if (contextGate) await contextGate; return new Map(); },
    parseAuctionGearSlots: slots => slots, auctionGearSlots: ["WRIST"], gearSlotCategoryPaths, catalogLoadoutItem,
    lookupGearEntities: async () => { contextStarts.push("constraints"); if (contextGate) await contextGate; return [record(999999)]; },
    currentGearSeason: () => ({ id: "synthetic", patch: "synthetic", expansionId: 11, activityNames: [] }),
    getRotationPreset: async () => ({ defaultRules: ["synthetic-rule"] }),
    schedulePlannerItemIcons: () => { mediaStarts++; if (mediaGate) void mediaGate.catch(() => {}); }, assertFreshMarket, auctionVariantKey,
    prepareGearLoadout: ({ selections }) => ({ equipment: armory.equipment,
      changes: selections.map(selection => ({ itemId: selection.candidate.itemId,
        bonusIds: selection.candidate.variants.find(variant => variant.key === selection.variantKey).bonusIds })) }),
    fetch: async (_url, options) => {
      const changes = JSON.parse(options.body).gearChanges ?? [];
      const key = JSON.stringify(changes);
      nativeCalls.set(key, (nativeCalls.get(key) ?? 0) + 1);
      const dps = 1000 + changes.reduce((sum, change) => sum + change.bonusIds[0] * 10, 0);
      return Response.json({ dps, dpsMean: dps,
        dpsError: 1, confidence: 95, iterations: 100, engine: currentEngine }, { headers: { "x-gildra-engine": "simulationcraft" } });
    } });
const signal = () => new AbortController().signal;
const progress = () => {};
let sequence = 0;
async function start(records, offers, reject, { reuse = false, ...input } = {}) {
  if (!reuse) auctionGearMechanicalCache.clear();
  fixture = { records, market: market(offers), reject };
  batches = { catalog: 0, details: 0, variants: 0, keys: new Set() };
  nativeCalls = new Map();
  const owner = `offline-discovery-${++sequence}`;
  const result = await runner.startAuctionGearSearchFromSnapshot({ characterSlug: "synthetic", budgetCopper: 1000,
    scenario: "single-target", locale: "en", selectedSlots: ["WRIST"], ...input }, character, armory, owner, "synthetic-unused-token", signal(), progress);
  const entry = searchStore.getAuctionGearSearch(owner, result.searchId);
  assert(entry);
  return { result, entry, owner, chunks: 1 };
}
async function finish(run) {
  while (!run.result.searchComplete) {
    assert(run.chunks++ < 100, "Discovery cursor did not converge");
    run.result = await runner.continueAuctionGearSearch(run.entry, signal(), progress, "synthetic-unused-token");
  }
  assert.equal(nativeCalls.get("[]"), 1, "Continuations must retain the baseline");
  return run;
}

// Known non-equipment is classified, not reported as missing catalog gear.
const recipe = { ...record(61001), tooltip: { blocks: [{ type: "subclass", class_id: 9, subclass_id: 6 }] } };
const bag = { ...record(61002), tooltip: { blocks: [{ type: "item_registry", class_id: 1, subclass_id: 0 }] } };
const quest = { ...record(61003), tooltip: { blocks: [{ type: "subclass", class_id: 12, subclass_id: 0 }] } };
const classified = await start([recipe, bag, quest, record(61004)], [offer(61001), offer(61002), offer(61003), offer(61004), offer(61005)]);
assert.equal(classified.result.coverage.balanced, true);
assert.equal(classified.result.dataComplete, false);
assert.equal(classified.result.searchLimited, true, "Missing catalog data must limit the published search");
assert.equal(classified.result.coverage.catalogUnmatchedItemIds, 1, "Only an absent ID is catalog-unmatched; known recipes, bags and quest items are not gear");
assert.equal(classified.result.coverage.itemsDetailed, 1, "Known nongear must not consume expensive detail/native work");
assert.equal(batches.catalog, 1, "All summary classes must be read once instead of separate class queries");

// Metadata must validate the engine again, but unchanged mechanics can reuse
// native results across owners/budgets/locales while prices remain current.
await start([record(62001)], [offer(62001)]);
assert.equal([...nativeCalls.values()].reduce((sum, count) => sum + count, 0), 2);
const repeated = await start([record(62001)], [offer(62001, 1, 15)], undefined, { reuse: true, budgetCopper: 2000, locale: "ru" });
assert.equal([...nativeCalls.values()].reduce((sum, count) => sum + count, 0), 0, "Budget/locale/new auction prices must not rerun the same verified mechanics");
assert.equal(batches.variants, 1, "Every fresh search must validate current native metadata before cache reuse");
assert.equal(repeated.result.items[0].lotCostCopper, 15, "Mechanical reuse must never reuse procurement prices");
currentEngine = "SimulationCraft offline-discovery-new-engine";
await start([record(62001)], [offer(62001)], undefined, { reuse: true });
assert.equal([...nativeCalls.values()].reduce((sum, count) => sum + count, 0), 2, "Changed current engine invalidates every baseline and item cache hit");
currentEngine = engine;
await start([record(62001)], [offer(62001)], undefined, { reuse: true, scenario: "aoe" });
assert.equal([...nativeCalls.values()].reduce((sum, count) => sum + count, 0), 2, "A different encounter must be measured independently");

// Restored completed checkpoints must verify the worker before even retained
// baseline/item measurements can be published without a new simulation call.
const restored = await start([record(62003)], [offer(62003)]);
restored.entry.context = runner.restoreAuctionGearContext(runner.snapshotAuctionGearContext(restored.entry.context));
currentEngine = "SimulationCraft changed-after-restoration";
await assert.rejects(() => runner.continueAuctionGearSearch(restored.entry, signal(), progress, "synthetic-unused-token"), /simulation_version_changed/);
currentEngine = engine;

// Unresolved optional imagery never gates actual native comparisons.
let releaseMedia;
mediaGate = new Promise(resolve => { releaseMedia = resolve; });
const mediaPending = await start([record(62002)], [offer(62002)]);
assert(mediaStarts > 0);
assert(mediaPending.result.items.some(item => item.comparison), "Native work and publication finish while optional media is still unresolved");
releaseMedia(); mediaGate = null;

// Actual media helper: scheduling returns before unresolved HTTP; the next
// response uses the exact cached image synchronously, and aborts are handled.
let resolveImage;
let imageCalls = 0;
const imageResponse = new Promise(resolve => { resolveImage = resolve; });
const mediaSource = await readFile(new URL("../lib/wow/gearPlannerMedia.ts", import.meta.url), "utf8");
const media = new vm.Script(strip(mediaSource) + "\n;({schedulePlannerItemIcons,applyCachedPlannerItemIcons})")
  .runInNewContext({ parseAuctionGearEnhancementMode, auctionEnhancementCatalogInfo, createAuctionGearDiagnostics, logAuctionGearDiagnostics, parseAuctionGearEncounter, parseAuctionGearCompareScenarios, evaluateAuctionGearScenarios, Map, Date, Number, AbortSignal, fetch: () => { imageCalls++; return imageResponse; } });
const target = { itemId: 62002 };
assert.equal(media.schedulePlannerItemIcons([target], "eu", "offline-token", signal()), undefined);
assert.equal(target.iconUrl, undefined);
assert.equal(imageCalls, 1);
resolveImage(Response.json({ assets: [{ key: "icon", value: "https://example.invalid/exact-item-icon.jpg" }] }));
await new Promise(setImmediate);
assert.equal(target.iconUrl, "https://example.invalid/exact-item-icon.jpg");
const cachedTarget = { itemId: 62002 };
media.applyCachedPlannerItemIcons([cachedTarget], "eu");
assert.equal(cachedTarget.iconUrl, target.iconUrl, "Cached exact identity imagery must be applied synchronously");
const cancelledMedia = new AbortController(); cancelledMedia.abort();
media.schedulePlannerItemIcons([{ itemId: 62003 }], "eu", "offline-token", cancelledMedia.signal);
await new Promise(setImmediate);

// The process-wide cache has a fixed TTL/capacity and cannot leak mutable values.
let cacheNow = 0;
const boundedCache = createAuctionGearMechanicalCache(() => cacheNow, 2, 100);
const measurement = { dps: 100, dpsError: 1, confidence: 95, iterations: 1000, engine };
boundedCache.set("a", measurement); boundedCache.set("b", measurement);
boundedCache.get("a", engine).dps = 1;
assert.equal(boundedCache.get("a", engine).dps, 100);
boundedCache.set("c", measurement);
assert.equal(boundedCache.get("b", engine), undefined, "Least recently used native result must be evicted");
assert.equal(boundedCache.get("a", ""), undefined, "Unverified metadata can never access a cached simulation");
assert.equal(boundedCache.get("a", `${engine}-changed`), undefined);
cacheNow = 101;
assert.equal(boundedCache.get("a", engine), undefined, "TTL expiration must force remeasurement");

// Independent upstream reads must start together; a barrier catches sequential
// awaits without relying on scheduler timings or sleeping in the test.
let releaseContext;
contextGate = new Promise(resolve => { releaseContext = resolve; });
contextStarts = [];
const preparing = start([record(1)], [offer(1)]);
await Promise.resolve(); await Promise.resolve();
const startedTogether = [...contextStarts].sort();
releaseContext(); contextGate = null;
const parallelContext = await preparing;
assert.deepEqual(startedTogether, ["constraints", "market", "presentation"], "Independent context reads must run concurrently");
await finish(parallelContext);

// First useful results must not wait for ten more native metadata batches.
// Transport work is counted deterministically; no wall-clock or live data claims.
const early = await start([record(1)], Array.from({ length: 120 }, (_, i) => offer(1, i + 1)));
console.log(JSON.stringify({firstResultNativeMetadataBatches:batches.variants,firstResultMeasuredChoices:early.result.items.filter(item=>item.comparison).length,domain:120}));
assert(batches.variants <= 1, "First result must be published after one usable variant batch, before further discovery");
assert(early.result.items.some(item=>item.comparison), "First batch must include actual native DPS comparisons");
assert(early.result.items.filter(item=>item.comparison).length <= 2, "Initial feedback must not wait for more than two new comparisons plus baseline");
assert.equal(early.result.searchComplete, false, "A fast first result must not pretend the remaining market was inspected");
const measuredCount = () => [...nativeCalls.values()].reduce((sum, count) => sum + count, 0);
const beforeAssembly = measuredCount();
const earlyAssembly = await runner.assembleAuctionGearSearch(early.entry, undefined, signal(), progress, "synthetic-unused-token");
assert(measuredCount() - beforeAssembly <= 8, "The first set must publish after at most eight new native comparisons");
assert(earlyAssembly.bestConfirmed, "Bounded assembly must retain its actually confirmed incumbent");
assert.equal(earlyAssembly.exhaustiveComplete, false, "The bounded first set cannot claim completion");
await finish(early);
assert.equal(early.result.items.length,120,"Publishing early must retain and eventually inspect the whole domain");
let completeAssembly = earlyAssembly;
for (let pass = 0; !completeAssembly.exhaustiveComplete; pass++) {
  assert(pass < 10, "Assembly must remain resumable to the full optimum");
  completeAssembly = await runner.assembleAuctionGearSearch(early.entry, undefined, signal(), progress, "synthetic-unused-token");
}
assert.equal(completeAssembly.comparison.candidateDps, 2200, "All 120 real effect choices remain in the completed native test domain");
assert.equal(nativeCalls.get("[]"), 1, "Early feedback and set assembly must reuse the exact baseline");

// The 240th record is no longer a permanent boundary; actual compatibility
// rejects cloth before any native probe and eventually reaches plate.
let run = await start([...Array.from({ length: 241 }, (_, i) => record(i + 1, { compatible: false })), record(242)],
  Array.from({ length: 242 }, (_, i) => offer(i + 1)));
assert.equal(run.result.discoveryComplete, false);
await finish(run);
assert.equal(run.result.items.length, 1);
assert.equal(run.result.items[0].itemId, 242);
assert.equal(run.result.coverage.itemsDetailed, 242);
assert.equal(batches.variants, 1, "Incompatible cloth must not consume native variant work");

// More than one turn of market IDs remains resumable; summary slot filtering avoids
// thousands of expensive details for unrelated slots.
run = await start([...Array.from({ length: 10001 }, (_, i) => record(i + 1, { slot: "Head" })), record(10002)],
  Array.from({ length: 10002 }, (_, i) => offer(i + 1)));
await finish(run);
assert.equal(run.result.coverage.itemsScanned, 10002);
assert.equal(run.result.coverage.itemsDetailed, 1);
assert.equal(run.result.items[0].itemId, 10002);
assert(run.chunks > 1);

// All exact variants, including fourth and >256th, eventually enter the pool.
run = await start([record(1)], Array.from({ length: 300 }, (_, i) => offer(1, i + 1)));
assert.equal(run.result.discoveryComplete, false);
assert(run.result.items.length < 300, "One continuation must remain bounded");
await finish(run);
assert.equal(run.result.items.length, 300);
assert(batches.keys.has(auctionVariantKey(offer(1, 4))));
assert(batches.keys.has(auctionVariantKey(offer(1, 300))));
assert.equal(run.result.dataComplete, true);
assert.equal(run.result.searchLimited, false);

// Cancellation does not consume work; disappearing and returning effects are
// re-queued even when their original queued batch was skipped as unavailable.
const discoveryInput = { locale: "en_US", region: "eu", token: "synthetic-unused-token", spec: "fury-warrior", characterLevel: 81,
  selectedSlots: ["WRIST"], context: run.entry.context.discoveryContext, signal: signal(), maxSteps: 1 };
fixture = { records: [record(1)], market: market([offer(1)]) };
const paused = discovery.createAuctionGearDiscovery(fixture.market, 1000);
await discovery.advanceAuctionGearDiscovery(paused, discoveryInput); // catalog
await discovery.advanceAuctionGearDiscovery(paused, discoveryInput); // details
discovery.refreshAuctionGearDiscovery(paused, market([]));
await discovery.advanceAuctionGearDiscovery(paused, discoveryInput); // skipped sold key
assert.equal(discovery.auctionGearDiscoveryOptions(paused).length, 0);
discovery.refreshAuctionGearDiscovery(paused, market([offer(1)]));
assert.equal(discovery.auctionGearDiscoveryComplete(paused), false);
await discovery.advanceAuctionGearDiscovery(paused, discoveryInput);
assert.equal(discovery.auctionGearDiscoveryOptions(paused).length, 1);
const cancelled = new AbortController(); cancelled.abort();
const untouched = discovery.createAuctionGearDiscovery(fixture.market, 1000);
await assert.rejects(discovery.advanceAuctionGearDiscovery(untouched, { ...discoveryInput, signal: cancelled.signal }), /aborted/i);
assert.equal(untouched.itemCursor, 0);

// Financial facts change independently from native effects. The cheapest lot
// changes, old cursors are discarded, measured DPS and baseline are retained.
run = await finish(await start([record(1)], [offer(1, 1, 10, 1001), offer(1, 1, 20, 1002)]));
let assembly = await runner.assembleAuctionGearSearch(run.entry, undefined, signal(), progress, "synthetic-unused-token");
assert.equal(assembly.purchases[0].auctionId, 1001);
const measuredBefore = JSON.stringify([...nativeCalls]);
fixture.market = market([offer(1, 1, 30, 1001), offer(1, 1, 20, 1002)]);
await runner.verifyAuctionGearSearch(run.entry, "synthetic-unused-token", signal(), false);
assembly = await runner.assembleAuctionGearSearch(run.entry, { excludedOptionIds: [] }, signal(), progress, "synthetic-unused-token");
assert.equal(assembly.purchases[0].auctionId, 1002);
assert.equal(assembly.spentCopper, 20);
assert.equal(assembly.marketChange.repricedLots, 1);
assert.equal(JSON.stringify([...nativeCalls]), measuredBefore, "Repricing must reuse effect simulations");
const soldOptionId = run.entry.context.options.find(option => option.auctionId === 1001).id;
fixture.market = market([offer(1, 1, 20, 1002)]);
await runner.verifyAuctionGearSearch(run.entry, "synthetic-unused-token", signal(), false);
assembly = await runner.assembleAuctionGearSearch(run.entry, { excludedOptionIds: [soldOptionId] }, signal(), progress, "synthetic-unused-token");
assert.equal(assembly.purchases[0].auctionId, 1002);
assert.equal(assembly.updatedSearch.items.length, 1, "Sold rows must not survive the refreshed result");
assert.equal(assembly.marketChange.removedLots, 1);
assert.equal(JSON.stringify([...nativeCalls]), measuredBefore);
assert.throws(() => runner.selectedAuctionGearAssemblyOptions(run.entry, { excludedOptionIds: ["foreign-option"] }), /invalid_auction_selection/);
assert.throws(() => runner.selectedAuctionGearAssemblyOptions(run.entry, { excludedOptionIds: undefined }), /invalid_auction_selection/);

// New item effects are discovered after refresh; the returned shopping list
// never preserves a sold, changed-variant or now over-budget old purchase.
fixture.market = market([offer(1, 1, 20, 1002), offer(1, 4, 40, 1004)]);
await runner.verifyAuctionGearSearch(run.entry, "synthetic-unused-token", signal(), false);
assembly = await runner.assembleAuctionGearSearch(run.entry, undefined, signal(), progress, "synthetic-unused-token");
assert.equal(assembly.purchases[0].auctionId, 1004);
assert.equal(assembly.updatedSearch.items.length, 2);
assert.equal(assembly.discoveryComplete, true);
fixture.market = market([offer(1, 1, 2000, 1002)]);
await runner.verifyAuctionGearSearch(run.entry, "synthetic-unused-token", signal(), false);
assembly = await runner.assembleAuctionGearSearch(run.entry, undefined, signal(), progress, "synthetic-unused-token");
assert.equal(assembly.purchases.length, 0);
assert.equal(assembly.spentCopper, 0);
assert.equal(assembly.updatedSearch.items.length, 0);
assert.equal(nativeCalls.get("[]"), 1);

// When the first selected slot rejects an item, check every compatible later slot.
run = await finish(await start([record(1)], [offer(1)], undefined, { selectedSlots: ["HEAD", "CHEST", "WRIST"] }));
assert.deepEqual(Array.from(run.entry.context.options, option => option.candidate.slotType), ["WRIST"]);
assert.equal(run.result.coverage.variantsRejected, 0);

// Finished discovery does not imply verified data coverage. Missing metadata,
// unsupported modifiers and unmatched catalog IDs stay explicit unknowns.
run = await finish(await start([record(1)], [offer(1)], new Set([auctionVariantKey(offer(1))])));
assert.equal(run.result.items.length, 0);
assert.equal(run.result.discoveryComplete, true);
assert.equal(run.result.dataComplete, false);
assert.equal(run.result.searchLimited, true);
assert.equal(run.result.coverage.variantsRejected, 1);
run = await finish(await start([], [offer(1)]));
assert.equal(run.result.coverage.catalogUnmatchedItemIds, 1);
assert.equal(run.result.dataComplete, false);
run = await finish(await start([record(1)], [{ ...offer(1), modifiers: [{ type: 1000, value: 1 }] }]));
assert.equal(run.result.coverage.unsupportedModifierLots, 1);
assert.equal(run.result.dataComplete, false);

// Unsupported account requirements and absent registry data are unknown
// eligibility, not evidence that the character cannot wear the item. Keep them
// excluded without making a native probe or claiming complete data coverage.
const profession = record(1);
profession.tooltip.blocks.push({ type: "item_requirements", required_level: 1, required_skill_id: 164 });
run = await finish(await start([profession], [offer(1)]));
assert.equal(run.result.items.length, 0);
assert.equal(run.result.discoveryComplete, true);
assert.equal(run.result.dataComplete, false);
assert.equal(run.result.searchLimited, true);
assert.equal(run.result.coverage.eligibilityUnverifiedItems, 1);
assert.equal(batches.variants, 0, "An unverified profession requirement must remain excluded before native variant work");
for (const field of ["class_id", "subclass_id", "inventory_type", "all-registry"]) {
  const missingRegistry = record(1);
  if (field === "all-registry") missingRegistry.tooltip.blocks = [];
  else delete missingRegistry.tooltip.blocks[0][field];
  run = await finish(await start([missingRegistry], [offer(1)], undefined, { selectedSlots: ["HEAD", "WRIST"] }));
  assert.equal(run.result.items.length, 0);
  assert.equal(run.result.discoveryComplete, true);
  assert.equal(run.result.dataComplete, false);
  assert.equal(run.result.coverage.eligibilityUnverifiedItems, 1, `Unverified equip field not counted: ${field}`);
  assert.equal(batches.variants, 0);
  fixture.market = market([]);
  await runner.verifyAuctionGearSearch(run.entry, "synthetic-unused-token", signal(), false);
  assert.equal(run.entry.context.coverage.eligibilityUnverifiedItems, 0, "Unavailable historical items must not keep current coverage incomplete");
}
run = await finish(await start([record(1, { compatible: false })], [offer(1)]));
assert.equal(run.result.items.length, 0);
assert.equal(run.result.coverage.eligibilityUnverifiedItems, 0);
assert.equal(run.result.dataComplete, true, "Known armor incompatibility is not missing eligibility data");

console.log("Auction discovery checks passed: bounded resumable catalog >6,000 IDs, compatibility before native work, all 300 exact variants, retained baseline/effect cache, refreshed prices/availability/new variants, safe historical selections, unknown eligibility versus known incompatibility and explicit unknown coverage (synthetic offline inputs only).");
