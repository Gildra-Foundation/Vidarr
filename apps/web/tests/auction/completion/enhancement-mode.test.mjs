import assert from 'node:assert/strict';
import test from 'node:test';
import { readFile } from 'node:fs/promises';
import { stripTypeScriptTypes } from 'node:module';
import vm from 'node:vm';
import { quickAuctionStatChoices } from '../../../lib/wow/auctionGearStatChoices.ts';
import { parseAuctionGearEnhancementMode, auctionGearAssemblyGoalComplete } from '../../../lib/wow/auctionGearEnhancementMode.ts';
import { advanceAuctionGearRunPolicy, createAuctionGearRunPolicy } from '../../../lib/wow/auctionGearRunPolicy.ts';
import { auctionGearResultMatchesIntent } from '../../../lib/wow/auctionGearResult.ts';
import { createAuctionGearDiagnostics, logAuctionGearDiagnostics } from '../../../lib/wow/auctionGearDiagnostics.ts';

test('mode validation and result identity preserve legacy enhanced semantics', () => {
  assert.equal(parseAuctionGearEnhancementMode(undefined), 'enhanced');
  for (const mode of ['equipment', 'enhanced']) assert.equal(parseAuctionGearEnhancementMode(mode), mode);
  for (const value of [null, '', 'quick', 'full', {}, [], true, 1]) assert.throws(() => parseAuctionGearEnhancementMode(value), /invalid_plan_request/);
  const intent = { budgetGold: '100', objective: 'dps', selectedSlots: ['HEAD'], scenario: 'single-target' };
  const result = { ...intent, budgetCopper: 1000000 };
  assert.equal(auctionGearResultMatchesIntent(intent, result), true);
  assert.equal(auctionGearResultMatchesIntent({ ...intent, enhancementMode: 'enhanced' }, result), true);
  assert.equal(auctionGearResultMatchesIntent({ ...intent, enhancementMode: 'equipment' }, result), false);
  assert.equal(auctionGearResultMatchesIntent(intent, { ...result, enhancementMode: 'equipment' }), false);
  assert.equal(auctionGearResultMatchesIntent({ ...intent, enhancementMode: 'equipment' }, { ...result, enhancementMode: 'equipment' }), true);
});

test('full equipment ignores irrelevant enhancements but waits for traversal and requested scenarios', () => {
  const result = { kind: 'assembly', enhancementMode: 'equipment', exhaustiveComplete: true,
    scenarioComparisonsComplete: true, enhancementOptimization: { complete: false } };
  assert.equal(auctionGearAssemblyGoalComplete(result), true);
  const step = value => advanceAuctionGearRunPolicy(createAuctionGearRunPolicy('full', 'assembly'), value, { jobId: 'fixture-job', canAssemble: true });
  assert.equal(step(result).next, null);
  assert.equal(step({ ...result, exhaustiveComplete: false }).next, 'assembly');
  assert.equal(step({ ...result, scenarioComparisonsComplete: false }).next, 'assembly');
});

test('explicit enhanced waits for an actual terminal stage; unavailable is honest terminal, absent legacy is unchanged', () => {
  const result = { kind: 'assembly', exhaustiveComplete: true };
  const step = value => advanceAuctionGearRunPolicy(createAuctionGearRunPolicy('full', 'assembly'), value, { jobId: 'fixture-job', canAssemble: true });
  assert.equal(step(result).next, null);
  assert.equal(step({ ...result, enhancementMode: 'enhanced' }).next, 'assembly');
  assert.equal(step({ ...result, enhancementMode: 'enhanced', enhancementOptimization: { complete: false, status: 'pending' } }).next, 'assembly');
  for (const status of ['ready', 'unavailable', 'no_affordable_configuration']) {
    assert.equal(step({ ...result, enhancementMode: 'enhanced', enhancementOptimization: { complete: true, status } }).next, null);
  }
});

async function runner(mode, { verified = true, stageComplete = true, aborted = false, failSave = false, scenarios = false, joint = false } = {}) {
  const source = await readFile(new URL('../../../lib/wow/auctionGearRunner.ts', import.meta.url), 'utf8');
  const start = source.indexOf('export async function assembleAuctionGearSearch(');
  const end = source.indexOf('\nexport async function ', start + 1);
  const phase = source.slice(source.indexOf('function setAuctionGearPhase('), source.indexOf('export async function continueAuctionGearSearch('));
  const input = { ...(mode !== undefined ? { enhancementMode: mode } : {}), compareScenarios: scenarios ? [{}] : [] };
  const option = { id: 'fixture-option', variantKey: 'fixture-variant', candidate: { variants: [{ key: 'fixture-variant',
    resolution: { ...(verified ? { enhancements: { status: 'verified' } } : {}) } }] } };
  const entry = { id: 'fixture-search', context: { input, options: [option], simulate: async () => assert.fail('unexpected direct simulation'), currentBySlot: new Map(), armory: { equipment: {} }, character: {} },
    latestSearchResult: { kind: 'search', items: [] }, retainedBaseline: {}, allowedKey: 'same' };
  if (joint) {
    entry.context.simulate.finalistKey = () => 'fixture-key';
    entry.retainedBaseline.iterations = 100;
  }
  const calls = { equipment: [], enhancement: [], exact: 0, scenarios: 0, saved: 0 }, publications = [];
  const controller = new AbortController(); if (aborted) controller.abort();
  const checkpoint = { best: { optionIds: ['fixture-option'] }, bestConfirmed: null, baseline: { engine: 'fixture', iterations: 750, confidence: 95 }, simulationCache: {} };
  const flush = async () => { calls.saved++; if (failSave && entry.latestAssemblyResult?.enhancementOptimization) throw Error('auction_storage_unavailable'); };
  const run = vm.runInNewContext(stripTypeScriptTypes(phase + source.slice(start, end)).replace('export ', '') + ';assembleAuctionGearSearch', {
    process: { env: {} }, // No private replay storage in this isolated assembly harness.
    Date, Map, Set, quickAuctionStatChoices, logAuctionGearDiagnostics, metricsFor: () => createAuctionGearDiagnostics(),
    selectedAuctionGearAssemblyOptions: () => entry.context.options, auctionFactsKey: () => 'same',
    auctionSelectionEffectKey: ([item]) => item.id, retainAuctionIncumbents: () => {},
    previewAuctionGearLeader: async (_entry,options) => { calls.preview=options.map(o=>o.id); },
    publicAuctionResult: (_context, value) => ({ ...value, ...input }),
    discoverAuctionOptions: async () => {}, retainAuctionSimulations: () => ({}),
    assembleAuctionGear: async request => { calls.equipment.push(request); return { checkpoint, result: { kind: 'assembly', exhaustiveComplete: !joint || !!entry.exhaustiveEnhancementState?.bareEquipment?.missing, purchases: [], bestConfirmed: null } }; },
    auctionEquipmentWinners: () => ({purchases:[],bestConfirmed:null,bestDpsConfirmed:null,bestValueConfirmed:null}),
    updateAuctionSearchResult: async () => entry.latestSearchResult,
    scheduleAuctionGearSearchSave: () => {}, flushAuctionGearSearch: flush, flushPendingAuctionGearSearch: flush,
    parseAuctionGearCompareScenarios: () => input.compareScenarios,
    evaluateAuctionEnhancementStage: async request => { calls.enhancement.push(request); return { complete: stageComplete, status: stageComplete ? 'ready' : 'pending', recommendations: [], searchLimited: true }; },
    advanceAuctionGearExhaustiveEnhancements: async request => {
      calls.exact++;
      const state = request.state ?? { cursor: {}, stage: { checkpoints: {} } };
      if (joint) state.bareEquipment={layouts:2,totalAssignments:"3",covered:true,missing:!verified,singles:{},leaders:{baseline:checkpoint.baseline}};
      request.onState(state);
      if (verified) calls.enhancement.push({ ...request, state });
      return { state, result: { complete: verified ? stageComplete : true, status: verified ? stageComplete ? 'ready' : 'pending' : 'unavailable',
        recommendations: [], searchLimited: true, reasons: verified ? [] : ['variant_enhancements_unknown'], traversal: 'exhaustive' } };
    },
    evaluateAuctionGearScenarios: async () => { calls.scenarios++; return []; }, withFreshEnhancementQuotes: value => value,
  });
  return { entry, calls, publications, execute: (full = false) => run(entry, undefined, controller.signal, () => {}, 'fixture-token', value => publications.push(value), full) };
}

test('a complete joint stage needs bare coverage before publishing completion or starting scenarios',async()=>{
  const h=await runner('enhanced',{joint:true,scenarios:true});
  const result=await h.execute(true);
  assert.equal(h.calls.equipment.length,1);assert.equal(h.calls.exact,1);
  assert.equal(h.calls.enhancement[0].trackBareEquipment,true);
  assert.equal(result.exhaustiveComplete,true);assert.equal(result.validCombinations,2);
  assert.equal(result.combinationCount,"3");assert.equal(result.scenarioComparisonsComplete,true);
  const gap=await runner('enhanced',{joint:true,verified:false,scenarios:true});
  assert.equal((await gap.execute(true)).exhaustiveComplete,false);
  assert.equal(gap.calls.scenarios,0);
  const fallback=await gap.execute(true);
  assert.equal(fallback.exhaustiveComplete,true);assert.equal(fallback.enhancementOptimization.status,'unavailable');
  assert.equal(fallback.scenarioComparisonsComplete,true);
});

test('actual Runner equipment mode skips all enhancement calls/state and keeps native equipment parameters', async () => {
  const h = await runner('equipment', { scenarios: true }); const result = await h.execute();
  assert.equal(h.calls.equipment.length, 1); assert.equal(h.calls.enhancement.length, 0);
  assert.equal(h.calls.exact, 0);
  assert.equal(h.calls.equipment[0].maxNewSimulations, 1); assert.equal(h.calls.equipment[0].baseline, h.entry.retainedBaseline);
  assert.equal(h.entry.enhancementState, undefined); assert.equal(result.enhancementOptimization, undefined);
  assert.equal(h.calls.scenarios, 1); assert.equal(result.scenarioComparisonsComplete, true);
});

test('actual Runner enhanced and legacy modes retain the stage, checkpoints, and pending scenario barrier', async () => {
  for (const mode of ['enhanced', undefined]) {
    const h = await runner(mode, { stageComplete: false, scenarios: true }); const result = await h.execute();
    assert.equal(h.calls.enhancement.length, 1); assert.equal(h.calls.scenarios, 0);
    assert.equal(h.calls.exact, mode === 'enhanced' ? 1 : 0);
    if (mode === 'enhanced') assert.equal(h.calls.enhancement[0].options.length, 1);
    assert.equal(h.calls.enhancement[0].baseline.iterations, 750); assert.equal(h.calls.enhancement[0].baseline.confidence, 95);
    assert.equal(result.enhancementOptimization.status, 'pending'); assert.equal(result.scenarioComparisonsComplete, false);
    assert.equal(h.calls.enhancement[0].state, mode === 'enhanced' ? h.entry.exhaustiveEnhancementState : h.entry.enhancementState);
    assert.equal(h.publications.at(-1).enhancementOptimization.status, 'pending');
  }
});

test('actual Runner explicit enhanced without exact metadata publishes unavailable and terminates, legacy omission remains unchanged', async () => {
  for (const mode of ['enhanced', undefined, 'equipment']) {
    const h = await runner(mode, { verified: false }); const result = await h.execute();
    assert.equal(h.calls.enhancement.length, 0);
    if (mode === 'enhanced') {
      assert.equal(result.enhancementOptimization.status, 'unavailable'); assert.equal(result.enhancementOptimization.complete, true);
      assert.equal(result.enhancementOptimization.searchLimited, true); assert.equal(auctionGearAssemblyGoalComplete(result), true);
      assert.equal(result.enhancementOptimization.reasons[0], 'variant_enhancements_unknown');
      assert(h.calls.saved >= 2, 'Unavailable terminal outcome passes the durable final checkpoint barrier');
      assert.equal(h.publications[0].enhancementOptimization, undefined, 'Earlier published equipment snapshots remain immutable');
    } else assert.equal(result.enhancementOptimization, undefined);
  }
});

test('actual Runner abort and failed durable stage publication cannot acknowledge an enhanced result', async () => {
  const aborted = await runner('equipment', { aborted: true }); await assert.rejects(aborted.execute(), { name: 'AbortError' });
  assert.equal(aborted.calls.equipment.length, 0); assert.equal(aborted.calls.enhancement.length, 0);
  const failed = await runner('enhanced', { failSave: true }); await assert.rejects(failed.execute(), /auction_storage_unavailable/);
  assert(failed.publications.every(result => !result.enhancementOptimization)); assert.equal(failed.entry.busy, false);
  const unavailable = await runner('enhanced', { verified: false, failSave: true });
  await assert.rejects(unavailable.execute(), /auction_storage_unavailable/);
  assert(unavailable.publications.every(result => !result.enhancementOptimization));
});

test('only full assembly enables equivalent bare armor measurements', async () => {
  for (const full of [false, true]) {
    const h = await runner('equipment');
    await h.execute(full);
    assert.equal(h.calls.equipment[0].reuseAppliedStats, full);
  }
});

for (const weighted of [true, false]) test('a filtered enhanced proposal resumes with the entire eligible market before certifying completion, weights: '+weighted, async () => {
  const h=await runner('enhanced',{joint:true});
  const armor=(id,strength)=>({id,costCopper:100,variantKey:id,candidate:{
    slotType:'CHEST',itemClassId:4,itemSubclassId:4,inventoryType:5,constraints:{},
    variants:[{key:id,itemLevel:120,resolution:{nativeNoItemEffects:true,engine:'simc',stats:{strength},
      enhancements:{status:'verified',socketCount:0}}}]}});
  h.entry.context.options=[armor('weaker',10),armor('stronger',11)];
  if (weighted) h.entry.retainedBaseline.auctionWeightsV1={};
  h.entry.allowedKey=undefined;
  const proposal=await h.execute(true);
  assert.deepEqual(h.calls.preview,['stronger']);
  assert.equal(h.calls.equipment[0].maxNewSimulations, 8);
  assert.equal(proposal.exhaustiveComplete,false);
  assert.equal(proposal.searchLimited,true);
  assert.equal(h.calls.exact,0);
  assert.equal((await h.execute(true)).exhaustiveComplete,true);
  assert.deepEqual(h.calls.enhancement[0].options,h.entry.context.options);
  assert.equal(h.calls.exact,1);
});

test('uncalibrated native sets start with a small exact wave, then resume full capacity',async()=>{
  for(const weighted of [false,true]){
    const h=await runner('enhanced',{joint:true,stageComplete:false});
    h.entry.context.simulate.concurrency=async()=>2;
    h.entry.context.simulate.batchSize=25;
    if(weighted)h.entry.retainedBaseline.auctionWeightsV1={};
    await h.execute(true);
    assert.equal(h.calls.enhancement[0].simulationBatchSize,weighted?25:2);
    const cursor=h.entry.exhaustiveEnhancementState;
    await h.execute(true);
    assert.equal(h.calls.enhancement[1].simulationBatchSize,25);
    assert.equal(h.calls.enhancement[1].state,cursor);
  }
});
