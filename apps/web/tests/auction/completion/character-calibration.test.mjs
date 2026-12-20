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
