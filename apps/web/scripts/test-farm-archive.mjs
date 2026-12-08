import assert from "node:assert/strict";
import {mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {createGearFarmJobStore} from "../lib/wow/gearFarm/jobs.ts";
import {parseFarmScope} from "../lib/wow/gearFarm/recovery.ts";
import {randomUUID} from "node:crypto";
const root=mkdtempSync(join(tmpdir(),"archive-test-"));
process.env.GILDRA_AUCTION_STATE_DIR=root;
process.env.AUTH_SECRET=randomUUID();
try {
 const scope=parseFarmScope({characterSlug:"secret-slug",profileKey:"profile",locale:"en",depth:1});
 const clientRequestId=Date.now()+":"+randomUUID();
 const job=createGearFarmJobStore().enqueue("alice",async()=>({activities:[],coverage:{}}),{scope,clientRequestId});
 await new Promise(resolve=>setImmediate(resolve));
 const restored=createGearFarmJobStore();
 assert.equal(restored.get("alice",job.id,scope).status,"completed");
 assert.equal(restored.discover("alice",scope,clientRequestId).id,job.id);
 assert.equal(restored.discover("bob",scope),null);
 assert.equal(restored.discover("alice",{...scope,depth:2}),null);
 assert.equal(createGearFarmJobStore({now:()=>Date.now()+8*86400000}).discover("alice",scope),null);
 const dir=join(root,"gear-farm-v3"),file=join(dir,readdirSync(dir)[0]);
 assert(!readFileSync(file).includes("secret-slug"));
 writeFileSync(file,"broken");
 assert.equal(restored.discover("alice",scope),null);
 console.log("PASS encrypted restart, ownership, expiry, scope and corruption");
} finally {rmSync(root,{recursive:true,force:true})}
