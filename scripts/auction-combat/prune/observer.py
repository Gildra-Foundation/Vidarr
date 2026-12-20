"""Generate an offline observer from the current benchmark. Use private files."""
from pathlib import Path
import sys

source = Path(__file__).resolve().parents[3]/"packages/gear-core/benchmarks/retail-simc.mjs"
text = source.read_text()
for old, new in [
    ("const worker=process.env.GEAR_TEST_WORKER;", "const worker=undefined;"),
    ("{assembleAuctionGear}", "{assembleAuctionGear,auctionPlanCost}"),
    ("records.push({key,score});",
     "records.push({key,score,body,cost:auctionPlanCost(selections),slots:selections.length});"),
    ("  return {offers:", """  if(globalThis.capture)
    writeFileSync(process.env.OUTPUT,JSON.stringify(records),{mode:0o600,flag:'wx'});
  return {offers:"""),
    ("  const row=await trial();", "  globalThis.capture=i===0;const row=await trial();"),
]:
    if text.count(old) != 1:
        raise ValueError("observer needs a protocol review")
    text = text.replace(old, new)
with Path(sys.argv[1]).open("x") as out:
    out.write(text)
