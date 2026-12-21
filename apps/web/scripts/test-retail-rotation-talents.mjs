import assert from "node:assert/strict";
import { missingRetailButtons, conflictsWithRetailBuild } from "../lib/wow/gear/retailTalents.ts";
import { createAuctionGearContextFromSnapshot } from "../lib/wow/auctionGearRunner.ts";
import { parseCombatPolicy } from "../lib/wow/gear/combatPolicy.ts";

// Public MID2 with the Warrior hash for the repository's 12.1.5 tree.
// It selects four active Fury talents but does not learn Avatar.
const code="CgEASWsDSHNyPDXnbxuIhH3ZdDAAAAAAgGDzMmZ2MzMzMDjZmZGzMzsMzMmZmZzYmBAAixy2ALgJYGmAzwGwMDjNAAYmhxYYMYM";
const spec="fury-warrior";
assert.deepEqual(missingRetailButtons(spec,code),["avatar"]);
for(const invalid of ["",code.slice(0,40),code.replace("SWs","TWs"),code.slice(0,4)+"A".repeat(22)+code.slice(26)])
  assert.equal(missingRetailButtons(spec,invalid),undefined);
assert.equal(missingRetailButtons("arms-warrior",code),undefined);
const policy=ability=>parseCombatPolicy({version:1,edition:"retail",spec,mode:"set",trinkets:false,consumables:false,buffs:[],rules:[{ability,conditions:[]}]},"retail");
assert.equal(conflictsWithRetailBuild(undefined,code),false);
assert.equal(conflictsWithRetailBuild(policy("bloodthirst"),code),false);
const stale=policy("avatar");
// The same choice override as TestFuryAvatarTalent, with the verified tree hash.
const learned=code.replace("MmZmZzYm","MmZmZxYm");
assert.deepEqual(missingRetailButtons(spec,learned),[]);
assert.equal(conflictsWithRetailBuild(stale,learned),false);
assert.equal(conflictsWithRetailBuild(stale,code),true);
assert.equal(conflictsWithRetailBuild({...stale,rules:[...policy("bloodthirst").rules,...stale.rules]},code),true);
await assert.rejects(createAuctionGearContextFromSnapshot({combatPolicy:stale},{playableClass:{id:1}},
  {activeSpecializationId:72,activeTalentLoadout:code},"",new AbortController().signal,()=>{}),/character_snapshot_changed/);
console.log("Retail Fury active talent checks passed");
