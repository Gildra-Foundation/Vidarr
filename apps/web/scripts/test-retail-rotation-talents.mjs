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

// Exercise selection bits independently of the legal point budget. SimC
// coverage of actual actions is in TestRetailTalentButtons.
import { talentImportSnapshot as snapshot } from "../components/wow/mythic/mythicTalentImport.ts";
import { getTalentSpecTheme } from "../lib/talentSpecThemes.ts";
import { retailControls } from "../lib/wow/gear/combatPolicy.ts";
function treeCode(specId, classId, selected) {
  const tree = snapshot.classes[classId];
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
  let bits = "";
  const write = (value, width) => {
    for (let i=0; i<width; ++i) bits += (value >> i) & 1;
  };
  write(snapshot.serializationVersion,8);
  write(specId,16);
  for (const byte of Buffer.from(tree.hash,"hex")) write(byte,8);
  for (const node of tree.order) {
    if (selected.has(node)) write(3,4); // selected, purchased, full rank, no choice
    else write(0,1);
  }
  write(0,(6-bits.length%6)%6);
  return bits.match(/.{6}/g).map(word => alphabet[parseInt([...word].reverse().join(""),2)]).join("");
}
let tested=0;
for (const [slug,buttons] of Object.entries(retailControls)) {
  const {specId,classId}=getTalentSpecTheme(slug);
  const talents=buttons.filter(b=>b.talentNode);
  const all=new Set(talents.map(b=>b.talentNode));
  assert.deepEqual(missingRetailButtons(slug,treeCode(specId,classId,all)),[],slug);
  for (const b of talents) {
    const node=snapshot.specs[specId].nodes.find(n=>n[0]===b.talentNode);
    assert.deepEqual(node?.slice(1,5),[1,0,0,0],slug+" "+b.key);
    assert.equal(node[5][0][0],b.spell);
    const removed=new Set(all);
    removed.delete(b.talentNode);
    const missing=missingRetailButtons(slug,treeCode(specId,classId,removed));
    const fallback=slug==="fire-mage" && b.key==="fire-blast";
    assert.equal(b.baseSpell,fallback?319836:undefined);
    assert.deepEqual(missing,fallback?[]:[b.key],slug+" "+b.key);
    const single=parseCombatPolicy({...stale,spec:slug,rules:[{ability:b.key,conditions:[]}]},"retail");
    assert.equal(conflictsWithRetailBuild(single,treeCode(specId,classId,removed)),!fallback);
    ++tested;
  }
}
assert.equal(tested,23);
console.log("Retail talent nodes verified",tested);
