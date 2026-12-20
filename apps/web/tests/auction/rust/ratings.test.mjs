import {test} from "node:test";
import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {combinedRingRatings90, ringScrollRating90, purchasedRingScrollRating90} from "../../../lib/wow/auctionRingRatings.ts";
import {gearNumbers} from "../../../lib/wow/auctionGearCore.ts";

test("Pinned ring coordinate, scroll level boundaries and unmapped IDs keep the original score keys",()=>{
  const digest=createHash("sha256");
  for(let id=5000;id<=8100;id++){
    digest.update(JSON.stringify([id,ringScrollRating90(id),...[9,10,69,70,120,121,170,171].flatMap(level=>
      [false,true].map(empty=>purchasedRingScrollRating90(id,level,empty)))]));
  }
  for(const id of [0,...Array.from({length:42},(_,i)=>7990+i)]) {
    for(const gem of [0,22459,115803,115805,115806,115813,127760,130215,130218,130219,130220,151585,168641,1234567]) {
      digest.update(JSON.stringify([id,gem,combinedRingRatings90(id,gem)]));
    }
  }
  const first=combinedRingRatings90(7994,115803);
  first[0]=0;
  assert.equal(combinedRingRatings90(7994,115803)[0],24);
  assert.equal(digest.digest("hex"),"6f5729dd3cd8673daa3fb0ac2fcd9ab30cf4e11be66410eb823f03767c8bb7a2");
});

test("Native score totals preserve the multiplicity of gem colors",()=>{
  const rows=new Float64Array([1,2,3,4,14278,2,3,4,5,14262,3,4,5,6,14262,4,5,6,7,0]);
  assert.deepEqual(Array.from(gearNumbers(73,rows,[],8)),[10,14,18,22,14262,14262,14278]);
});
