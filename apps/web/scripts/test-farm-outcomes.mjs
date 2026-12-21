import assert from "node:assert/strict";
import {foreverEmpty} from "../lib/wow/gear/foreverOutcome.ts";
for(const lang of ["en","ru"]) {
  const messages=[{domainSize:"1",source:"loot"},{domainSize:"1",budgetCopper:0},{domainSize:"1",budgetCopper:100},
    {mode:"quick",domainSize:"100"},{scored:1},{scored:5,domainExhausted:true}].map(job=>foreverEmpty(job,lang));
  assert.equal(new Set(messages).size,6);
  assert(messages.every(m=>m.length>15 && /[а-я]/i.test(m)===(lang==="ru")));
}
