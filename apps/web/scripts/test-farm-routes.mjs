import assert from "node:assert/strict";
import {observedRoute} from "../lib/wow/gear/routes.ts";
const places=["a","b","c"].map(id=>({id,items:[{id:1},{id:2}]}));
const runs=[{id:"a",seconds:900,drops:[1,2]},{id:"a",seconds:900,drops:[]},{id:"b",seconds:1200,drops:[1]}];
const [b,a,c]=observedRoute(places,runs);
assert.equal(b.id,"b");assert.equal(a.rate,.5);assert.equal(a.timePerSuccess,1800);
assert.equal(c.rate,null);assert.equal(c.average,null);
assert.equal(observedRoute(places,[...runs,{id:"b",seconds:1200,drops:[]}])[0].id,"a");
assert.equal(observedRoute(places,[{id:"a",seconds:300,drops:[]}])[0].timePerSuccess,null);
assert.throws(()=>observedRoute(places,[{id:"a",seconds:-1,drops:[]}]));
console.log("PASS observed time and eligible drops, missing data, joint drops, route reorder");

// An untracked item cannot be counted as a failed drop after the goal changes.
assert.equal(observedRoute(places,[{id:"a",seconds:600,drops:[],tracked:[1]}])[0].runs,0);
assert.equal(observedRoute(places,[{id:"a",seconds:600,drops:[],tracked:[1,2]}])[0].runs,1);
