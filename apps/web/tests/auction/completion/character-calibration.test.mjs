import test from "node:test";
import assert from "node:assert/strict";
import { retailCalibration, accountCharacterTab, activeCalibration } from "../../../lib/wow/gear/characterCalibration.ts";

const snapshot = {slug:"eu--realm--hero", specialization:{role:"melee"}, activeTalentLoadout:"private", gear:[{id:1}]};
test("opening a damage character and opening the default finder use the same private request", () => {
  const request = retailCalibration(snapshot,"ru");
  assert.deepEqual(JSON.parse(request), {characterSlug:snapshot.slug, locale:"ru",
    scenario:"single-target", fightLengthSeconds:120, targets:1});
  assert.equal(request, retailCalibration(snapshot,"ru",{scenario:"single-target",fightLengthSeconds:120,targets:1}));
  assert.notEqual(request, retailCalibration(snapshot,"en"));
  assert.notEqual(request, retailCalibration({...snapshot,slug:"other"},"ru"));
  assert.notEqual(request, retailCalibration(snapshot,"ru",{scenario:"aoe",fightLengthSeconds:60,targets:5}));
  assert.ok(retailCalibration({...snapshot,specialization:{role:"ranged"}},"ru"));
});
test("no speculative work for missing profiles, unsupported roles or account-wide tabs", () => {
  for (const role of ["healer","tank","support",undefined])
    assert.equal(retailCalibration({...snapshot,specialization:{role}},"en"),null);
  for (const data of [undefined,null,{...snapshot,activeTalentLoadout:null},{...snapshot,slug:""}])
    assert.equal(retailCalibration(data,"en"),null);
  for (const tab of ["characters","alts","favorites","settings"]) assert.equal(accountCharacterTab(tab),false);
  for (const tab of ["overview","builds","gear","weekly","history"]) assert.equal(accountCharacterTab(tab),true);
});
test("opening the picker cannot interrupt an identical request or retain another character's override", () => {
  const request = retailCalibration(snapshot,"ru");
  assert.equal(activeCalibration(request,undefined),request);
  assert.equal(activeCalibration(request,request),request);
  assert.equal(activeCalibration(request,null),null);
  assert.equal(activeCalibration(null,request),null);
  assert.equal(activeCalibration(request,"new encounter"),"new encounter");
});

import { foreverFaction, foreverCalibration, savedCalibration, confirmSavedHouse } from "../../../lib/wow/gear/characterCalibration.ts";
import rules from "../../../../../scripts/forever-auction/equipment-rules.json" with {type:"json"};
const profile = race => ({player:{race,level:60},encounter:{duration:120}});
const houses = [{id:111,faction:1},{id:113,faction:2},{id:115,faction:3}];

test("all named and numeric WoWSims races agree with the scorer for player and raid exports", () => {
  for (const [race,id] of Object.entries(rules.races)) {
    const expected = rules.factions[race] || undefined;
    assert.equal(foreverFaction(profile(race)),expected);
    assert.equal(foreverFaction({raid:{parties:[{players:[{race:id}]}]}}),expected);
  }
  for(const p of [undefined,{},profile("toString"),profile("RaceUnknown"),profile(-1)]) {
    assert.equal(foreverFaction(p),undefined);
    assert.equal(savedCalibration(p),null);
  }
});
test("saved profiles use the same calibration as the picker with either default faction", () => {
  for (const [race,house] of [["RaceOrc",113],["RaceHuman",111]]) {
    const actor = profile(race);
    const selection = savedCalibration(actor);
    assert.equal(selection,foreverCalibration({profile:actor,house,budgetGold:10000}));
    const request = JSON.parse(selection);
    assert.equal(request.house,house);
    assert.deepEqual(Object.keys(request).sort(),["budgetGold","house","mode","profile","source"]);
    assert.equal(confirmSavedHouse(request,{signedIn:true,houses}),house);
    assert.equal(confirmSavedHouse(request,{signedIn:false,houses}),null);
    assert.equal(confirmSavedHouse(request,{signedIn:true,houses:[]}),null);
    assert.equal(confirmSavedHouse(request,{signedIn:true,houses:houses.filter(h=>h.id!==house)}),115);
    assert.equal(confirmSavedHouse(request,{signedIn:true,houses:houses.filter(h=>h.id!==house&&h.id!==115)}),null);
    assert.notEqual(selection,foreverCalibration({profile:actor,house,budgetGold:10000,encounter:{scenario:"aoe",fightLengthSeconds:60,targets:5}}));
  }
});
