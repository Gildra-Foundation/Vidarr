import assert from "node:assert/strict";
import {formatDps} from "../lib/wow/gear/formatDps.ts";

for(const lang of ["ru","en"]){
  const local=text=>lang==="ru"?text.replace(".",","):text;
  for(const [value,text] of [
    [0,"0"],[-0,"0"],[1.5377623486967,"1.54"],[0.0035491501436746725,"0.0035"],
    [0.0031160525472716635,"0.0031"],[0.0017080523294980099,"0.0017"],
    [0.0018385784659846322,"0.0018"],[-0.00001246,"-0.000012"],[0.01,"0.01"],
  ])assert.equal(formatDps(value,lang),local(text));
  assert.equal(formatDps(0.00000379,lang,4),local("3.8E-6"));
  assert.equal(formatDps(0.000123,lang,3),local("0.00012"));
  for(const n of [Number.MIN_VALUE,1e-10,1e-5,0.00099,0.00499,0.005,0.00999,0.1]){
    for(const d of [2,3,4])for(const v of [n,-n]){
      const result=formatDps(v,lang,d);
      assert(result.length<13&&/[1-9]/.test(result)&&result.startsWith("-")===(v<0));
    }
  }
}
console.log("PASS localized DPS values, native and primary standard errors, tiny gains, stat weights and exact zero");
