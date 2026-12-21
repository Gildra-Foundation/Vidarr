/** Build each mutant in an isolated tree. A build failure or unrelated
 * exception never counts as detection; require a failing assertion. */
import {mkdtempSync,readFileSync,readdirSync,writeFileSync,copyFileSync,rmSync} from "node:fs";
import {spawnSync} from "node:child_process";
import {fileURLToPath} from "node:url";
import {tmpdir} from "node:os";
import {join} from "node:path";
import assert from "node:assert/strict";

const root=fileURLToPath(new URL("../",import.meta.url));
const web=join(root,"../../apps/web");
const work=mkdtempSync(join(tmpdir(),"retail-gear-"));
const cases=[
  ["weights","fraction.min(1.).copysign(x)","fraction.min(1.)","completion/retail-weights"],
  ["weights","(40., 39.)","(40., 40.)","completion/retail-weights"],
  ["weights","x.abs() > 320.","x.abs() > 420.","completion/retail-weights"],
  ["enhancements","v.total_cmp(&offsets[low])","v.total_cmp(&offsets[high])","rust/pruning-order"],
  ["jewelry","new_left == left","new_left != left","rust/jewelry-permutations"],
  ["retail","if x > y && y > 0.","if x >= y && y > 0.","rust/traversal"],
  ["results","rows[i][6] as u8 & bit != 0","rows[i][6] as u8 & bit == 0","rust/display"],
  ["results","dps(peak) - dps(i) <= margin","dps(peak) - dps(i) <= 0.1 * margin","rust/public-results"],
  ["results","value.or(best)","best.or(value)","rust/public-results"],
  ["results","peak - rows[6] <= margin","peak - rows[6] > margin","rust/public-results"],
  ["results","gain(b).total_cmp(&gain(a))","gain(a).total_cmp(&gain(b))","rust/single-reports"],
  ["results","next.is_none_or(|j| dps > data[j])","next.is_none_or(|j| dps >= data[j])","rust/single-reports"],
  ["results","let confirmed = row[0] > 0. && row[3] != 0.","let confirmed = row[0] > 0. || row[3] != 0.","rust/scenario-receipts"],
  ["retail_equip","price(i) > left","price(i) >= left","rust/armor-seeds"],
  ["prices","if total <= cap","if total < cap","rust/renewal"],
  ["enhancements","if total > limit","if total >= limit","rust/enhancements"],
  ["enhancements","count as f64 > cap","count as f64 >= cap","rust/enhancements"],
  ["enhancements","singles.into_iter().take(4)","singles.into_iter().take(3)","rust/enhancements"],
  ["enhancements","row[1] - row[2]","row[1] + row[2]","rust/order"],
  ["enhancements","gain / row[1]","gain * row[1]","rust/order"],
  ["catalog","level >= required","level > required","rust/catalog"],
  ["catalog","33.63146077","43.63146077","rust/catalog"],
  ["results","x / (a - base) - y / (b - base)","y / (b - base) - x / (a - base)","rust/enhancements"],
  ["retail","if price > remaining","if price >= remaining","rust/traversal"],
  ["prices","if used >= stock","if used > stock","rust/prices"],
  ["retail_equip","spec == 72 && matches!(sub, 1","spec == 72 && matches!(sub, 0","rust/specs"],
  ["cursor","if op == 3 { axis + 1 }","if op == 3 { axis }","rust/traversal"],
  ["modifiers","id == 10395.","id == 10396.","rust/modifiers"],
  ["weights","x.clamp(-step, step)","x.clamp(-step, step + 1.)","completion/retail-weights"],
  ["results","1.96 *","1.95 *","rust/leaders"],
  ["results","price < old_price","price > old_price","rust/leaders"],
  ["allocation","subset.count_ones() as f64 >","subset.count_ones() as f64 >=","performance/effect-allocation"],
  ["substitutions","if best[&key] < lower","if best[&key] <= lower","rust/substitutions"],
  ["substitutions","if price > min","if price >= min","rust/substitutions"],
  ["jewelry","price(a + b) < lower","price(a + b) <= lower","rust/substitutions"],
  ["jewelry","gem[1] < lower + z","gem[1] <= lower + z","rust/substitutions"],
  ["midnight","if third < total","if third <= total","rust/midnight"],
  ["midnight","if count >= needed","if count > needed","rust/midnight"],
  ["results","out[5] = if objective == 1.","out[5] = if objective != 1.","rust/leaders"],
];
const env={...process.env,CARGO_TARGET_DIR:join(work,"target"),
  GILDRA_GEAR_WASM:join(work,"target/wasm32-unknown-unknown/release/gear.wasm")};
const build=()=>{
  const run=spawnSync("cargo",["build","--locked","--release","--target","wasm32-unknown-unknown"],{cwd:work,env,encoding:"utf8"});
  assert.equal(run.status,0,run.stderr);
};
const test=names=>spawnSync(process.execPath,["--experimental-transform-types","--no-warnings","--import",
  "./tests/auction/resolve.mjs","--test",...names.map(name=>"tests/auction/"+name+".test.mjs")],
  {cwd:web,env,encoding:"utf8",timeout:120_000,maxBuffer:16<<20});

try {
  for(const name of readdirSync(root).filter(n=>n.endsWith(".rs") || ["Cargo.lock","Cargo.toml"].includes(n)))
    copyFileSync(join(root,name),join(work,name));
  build();
  const control=test([...new Set(cases.map(row=>row[3]))]);
  assert.equal(control.status,0,control.stdout+control.stderr);
  for(const [mod,from,to,name] of cases){
    const path=join(work,mod+".rs"), source=readFileSync(path,"utf8");
    assert.equal(source.split(from).length,2,"Stale mutation: "+from);
    try {
      writeFileSync(path,source.replace(from,to));
      build();
      const result=test([name]);
      assert.equal(result.status,1,"Survived or failed to run: "+to);
      assert.match(result.stdout,/ERR_ASSERTION/,result.stdout+result.stderr);
      console.log("Detected",mod,to);
    } finally {writeFileSync(path,source)}
  }
} finally {rmSync(work,{force:true,recursive:true})}
