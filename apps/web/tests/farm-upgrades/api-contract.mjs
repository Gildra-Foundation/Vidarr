import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
import ts from 'typescript';
import {createHash} from 'node:crypto';
assert(vm.SourceTextModule,'Run with --experimental-vm-modules');
// Actual route code with isolated auth/queue/dependency boundaries; no HTTP,
// account, worker, catalog or production access occurs in this contract test.
let authenticated=true;const calls=[];
const context=vm.createContext({Request,Response,URL,Buffer,AbortSignal,Uint8Array});
const modules={
 'node:crypto':{createHash},
 'next/server':{NextResponse:{json:(value,init)=>new Response(JSON.stringify(value),{...init,headers:{'Content-Type':'application/json',...init.headers}})}},
 '@/auth':{auth:async()=>authenticated?{battleNetAccessToken:'synthetic-contract-never-sent'}:null},
 '@/lib/wow/gearFarm/runner':{runGearFarmPlan:async input=>{calls.push(input);return {}}},
 '@/lib/wow/gearFarm/jobs':{enqueueGearFarmJob:(_owner,task)=>{void task(AbortSignal.timeout(1000),()=>{});return {id:'contract',status:'queued'}},getGearFarmJob:()=>null,cancelGearFarmJob:()=>null},
};
const code=ts.transpileModule(readFileSync(new URL('../../app/api/wow/gear-farm-plans/route.ts',import.meta.url),'utf8'),{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022}}).outputText;
const route=new vm.SourceTextModule(code,{context});
await route.link(async specifier=>{const values=modules[specifier];assert(values,`Unexpected dependency ${specifier}`);return new vm.SyntheticModule(Object.keys(values),function(){for(const [key,value]of Object.entries(values))this.setExport(key,value)},{context})});
await route.evaluate();const POST=route.namespace.POST;
const request=body=>new Request('https://gildra.test/api/wow/gear-farm-plans',{method:'POST',headers:{host:'gildra.test','Content-Type':'application/json'},body:JSON.stringify({characterSlug:'synthetic',locale:'en',...body})});
for(const keyLevel of [0,1,11,2.5,null,'10',{},false]){const response=await POST(request({keyLevel}));assert.equal(response.status,400);assert.equal((await response.json()).error,'invalid_plan_request')}
assert.equal(calls.length,0,'Invalid levels must not enqueue native work');
for(const body of [{},{keyLevel:2},{keyLevel:10}])assert.equal((await POST(request(body))).status,202);
assert.deepEqual(calls.map(input=>input.keyLevel),[2,2,10]);
authenticated=false;const response=await POST(request({keyLevel:10}));assert.equal(response.status,401);assert.equal(response.headers.get('cache-control'),'private, no-store');assert.equal(calls.length,3);
console.log(JSON.stringify({status:'passed',checks:['actual route validates key type and 2..10 bounds','invalid input never enqueued','default2 and explicit key forwarded','owner auth boundary preserved']}));
