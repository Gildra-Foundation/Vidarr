import test from "node:test";
import assert from "node:assert/strict";
import {pick,presets} from "./picker.mjs";

for(const edition of ["retail","forever"]){
  const input={edition,budget:4,offers:presets[edition],objective:"dps"};
  test(edition+" selects affordable upgrades and respects zero budget",async()=>{
    const full=await pick(input);
    assert.ok(full.dps>full.baseline);
    assert.equal(full.price,edition==="retail"?3:1);
    const empty=await pick({...input,budget:0});
    assert.equal(empty.price,0);
    assert.equal(empty.baseline,empty.dps);
    assert.equal(empty.winner,undefined);
    assert.equal((await pick({...input,objective:"value"})).price,1);
  });
  test(edition+" rejects invalid prices",async()=>{
    await assert.rejects(pick({...input,offers:[{item:1,price:-1}]}));
  });
}
