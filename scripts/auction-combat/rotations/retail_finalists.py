"""Generate a private replay-only observer for the pinned Retail benchmark."""
from pathlib import Path
import sys

source=Path(__file__).resolve().parents[3]/"packages/gear-core/benchmarks/retail-simc.mjs"
text=source.read_text()
key="    const key=digest(body);"
if text.count(key)!=1:
    raise ValueError("Check replay protocol")
text=text.replace('const worker=process.env.GEAR_TEST_WORKER;', 'const worker=undefined;')
text=text.replace('{assembleAuctionGear}', '{assembleAuctionGear,auctionPlanCost}')
text=text.replace('const records=[];', '''const records=[];
  const observed=new Set();
  let duplicates=0, finalists=0, required=0, invalid=0, witnesses=0;
  const paid=[];''')
text=text.replace(key,key+'''
    if(precision==="auction-finalist"){
      finalists++;
      if(globalThis.audit){
        // Compare complete serialized requests, never only the digest.
        const actual=JSON.stringify(body);
        if(observed.has(actual))duplicates++;
        observed.add(actual);
        const cost=auctionPlanCost(selections);
        if(cost>input.budgetCopper)invalid++;
        if(selections.length<=1)required++;
        if(cost>0 && cost<=input.budgetCopper)paid.push(cost);
      }
    }''')
text=text.replace('  const row=await trial();','''  globalThis.audit=i>=0 && [1,2,5,6,9].includes(i);
  const started=process.cpuUsage();
  const row=await trial();
  if(i>=0)console.log(JSON.stringify({side:+globalThis.audit,ms:row.elapsed,
     cpu:process.cpuUsage(started),rss:process.resourceUsage().maxRSS,
     calls:row.calls,fights:row.fights,finalists:row.finalists,
     duplicates:row.duplicates,required:row.required,invalid:row.invalid,witnesses:row.witnesses}));''')
text=text.replace('return {offers:input.options.length',"""
  // Under the score protocol alone a fresh independent 750-run result
  // has no useful upper bound. Produce an explicit counterexample to
  // rejecting a paid row from the screen, even against all measured scores.
  const final=records.filter(r=>r.score.iterations===750);
  if(paid.length){
    const base=final[0].score;
    const maxDps=Math.max(...final.map(r=>r.score.dps));
    const maxError=Math.max(...final.map(r=>r.score.dpsError));
    for(const price of paid){
      // Every paid receipt costs at least one copper.
      const gain=4*(maxDps+maxError+1)*(price+1);
      const possible=base.dps+gain;
      assert(Number.isFinite(possible)&&possible>maxDps);
      assert(gain>1.96*Math.hypot(base.dpsError,maxError)&&gain/price>maxDps);
      witnesses++;
    }
  }
  return {finalists,duplicates,required,invalid,witnesses,offers:input.options.length""")
if 'const observed=new Set()' not in text or 'globalThis.audit=i' not in text:
    raise ValueError("Missing observer")
with Path(sys.argv[1]).open('x') as out:
    out.write(text)
