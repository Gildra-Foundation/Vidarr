import assert from "node:assert/strict";
import {foreverStorage} from "../lib/wow/gear/foreverStorage.ts";

const bank={format:"wowarcana-bank-v1",edition:"forever",level:60,name:"Control Test",realm:"Realm",
  equipped:Array.from({length:17},()=>({})),bags:[{id:19147}],bank:[{id:19147},{id:11118,randomSuffix:13093}]};
const preview=x=>foreverStorage(JSON.stringify(x));
assert.deepEqual(preview(bank),{kind:"bank",name:bank.name,realm:bank.realm,bags:1,bank:2,data:bank});
for(const diff of [{name:""},{realm:" "},{format:"unknown"},{edition:"retail"},{level:59},{confirmed:true},
  {equipped:bank.equipped.slice(1)},{bank:null},{bags:Array(512).fill({})},{name:123}]){
  assert.deepEqual(preview({...bank,...diff}),{kind:"invalid"});
}
assert.equal(preview({...bank,bank:[],bags:[]}).kind,"bank");
assert.equal(preview({items:[{id:19147}]}).kind,"bags");
assert.equal(preview({items:[],confirmed:true}).kind,"invalid");
assert.equal(preview({items:[{id:19147}],bank:[]}).kind,"invalid");
assert.equal(foreverStorage(" {").kind,"invalid");
assert.equal(foreverStorage("# SimC profile"),undefined);
assert.equal(foreverStorage(""),undefined);
console.log("PASS Forever bank preview, exact edition, bags, realm, rejected consent and item limits");
