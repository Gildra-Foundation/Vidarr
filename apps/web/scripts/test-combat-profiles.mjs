import assert from "node:assert/strict";
import {mkdtempSync,rmSync,readdirSync,readFileSync,writeFileSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {combatStore} from "../lib/wow/gear/combatStore.ts";
import {parseCombatPolicy} from "../lib/wow/gear/combatPolicy.ts";

const tmp=mkdtempSync(join(tmpdir(),"combat-profile-test-"));
process.env.GILDRA_AUCTION_STATE_DIR=tmp;
process.env.AUTH_SECRET="temporary isolated test secret";
try {
  const store=(owner="a",name="main")=>combatStore(owner,"forever",name,"warrior-fury");
  const policy={version:1,edition:"forever",spec:"warrior-fury",mode:"set",trinkets:true,consumables:false,buffs:[],
    rules:["whirlwind","bloodthirst"].map(ability=>({ability,conditions:[]}))};
  assert.equal(parseCombatPolicy({...policy,reactionMs:500},"forever").reactionMs,500);
  for(const reactionMs of [null,0,1.5,1501,"100"])assert.throws(()=>parseCombatPolicy({...policy,reactionMs},"forever"));
  assert.throws(()=>parseCombatPolicy({...policy,edition:"retail",spec:"fury-warrior",reactionMs:500},"retail"));
  assert.throws(()=>parseCombatPolicy({...policy,invulnerableSeconds:3},"forever"));
  assert.throws(()=>parseCombatPolicy({...policy,queueLagMs:50},"forever"));
  assert.throws(()=>parseCombatPolicy({...policy,movementYards:28},"forever"));
  const encounter={scenario:"aoe",fightLengthSeconds:90,targets:4};
  const payload={action:"save",revision:"",name:"Fury",combatPolicy:policy,encounter};
  const retail=()=>combatStore("a","retail","main","fury-warrior");
  const timed={...policy,edition:"retail",spec:"fury-warrior",mode:"priority",queueLagMs:150,movementYards:28};
  const saved=retail().change({...payload,combatPolicy:timed});
  const timedProfile=retail().read().profiles[0];
  assert.deepEqual(timedProfile.combatPolicy,timed);
  assert.deepEqual(timedProfile.encounter,encounter);
  const update={...payload,revision:saved.revision,id:timedProfile.id};
  assert.throws(()=>retail().change({...update,combatPolicy:{...timed,queueLagMs:151}}));
  assert.deepEqual(retail().read(),saved);
  const defaults={...timed};
  delete defaults.queueLagMs;
  retail().change({...update,combatPolicy:defaults});
  assert.deepEqual(retail().read().profiles[0].combatPolicy,defaults);
  const incomplete={version:1,edition:"retail",spec:"devourer-demon-hunter",mode:"set",rules:[{ability:"void-ray",conditions:[]}],trinkets:false,consumables:false,buffs:[]};
  assert.deepEqual(parseCombatPolicy(incomplete,"retail"),incomplete);
  const devourer=combatStore("b","retail","other",incomplete.spec);
  assert.throws(()=>devourer.change({...payload,combatPolicy:incomplete}),/invalid_profile/);
  const fixed={...incomplete,rules:[...incomplete.rules,{ability:"consume",conditions:[]}]};
  devourer.change({...payload,combatPolicy:fixed});
  assert.deepEqual(devourer.read().profiles[0].combatPolicy,fixed);
  assert.throws(()=>store().change({...payload,encounter:{...encounter,combatPolicy:policy}}));
  const first=store().change(payload);
  assert.deepEqual(store().read(),first);
  assert.equal(store("b").read().profiles.length,0);
  assert.equal(store("a","alt").read().profiles.length,0);
  assert.equal(store().change(payload).conflict,true);
  // A read failure must never turn an existing library into a new empty one.
  const dir=join(tmp,"combat-profiles-v1");
  const files=readdirSync(dir).map(entry=>join(dir,entry));
  const originals=files.map(file=>readFileSync(file));
  try {
    for(const file of files)writeFileSync(file,"incomplete");
    assert.throws(()=>store().read(),/storage_unavailable/);
    assert.throws(()=>store().change(payload),/storage_unavailable/);
    for(const file of files)assert.equal(readFileSync(file,"utf8"),"incomplete");
  } finally {files.forEach((file,i)=>writeFileSync(file,originals[i]));}
  assert.deepEqual(store().read(),first);
  const second=store().change({...payload,revision:first.revision,name:"Copy"});
  assert.equal(second.profiles.length,2);
  assert.notEqual(second.profiles[0].id,second.profiles[1].id);
  const id=second.profiles[0].id;
  const edited=store().change({...payload,id,revision:second.revision,name:"Renamed"});
  assert.equal(edited.profiles[0].name,"Renamed");
  assert.deepEqual(edited.profiles[0].encounter,encounter);
  const remaining=store().change({action:"delete",id,revision:edited.revision});
  assert.equal(remaining.profiles.length,1);
  assert.equal(remaining.profiles[0].name,"Copy");
  for(const delta of [{version:2},{edition:"retail"},{rules:[]},{rules:[policy.rules[0],policy.rules[0]]},
    {rules:[{ability:"bloodthirst",conditions:[{kind:"rage",op:"gte",value:101}]}]}, {actions:"anything"}])
    assert.throws(()=>parseCombatPolicy({...policy,...delta},"forever"));
  assert.deepEqual(parseCombatPolicy({...policy,rules:[...policy.rules].reverse()},"forever"),policy);
  assert.throws(()=>combatStore("a","retail","main","warrior-fury"));
  console.log("Combat profiles: ownership, CRUD, revision conflicts, normalization and mutations passed");
} finally {rmSync(tmp,{recursive:true,force:true});}

const {incompatibleTalents}=await import("../lib/wow/gear/combatPolicy.ts");
const stackRule={spec:"warrior-fury",rules:[{ability:"bloodthirst",conditions:[{kind:"stacks",op:"gte",value:2}]}]};
assert.equal(incompatibleTalents(stackRule,"30303213002-050530045122100231"),false);
assert.equal(incompatibleTalents(stackRule,"30303213002-050530045122100201"),true);
