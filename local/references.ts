import {readFileSync} from "node:fs";
import {gunzipSync} from "node:zlib";
import {getAuctionItemReferences as fetchItems} from "@/lib/wow/auctionItemReference.ts";
export * from "@/lib/wow/auctionItemReference.ts";

// File markets can use archived public item facts. Missing facts stay unverified.
const facts=new Map(JSON.parse(gunzipSync(readFileSync("local/items.json.gz")).toString()));
export async function getAuctionItemReferences(ids,region,token,signal,locale,nonEquipment){
  if(!process.env.VIDARR_MARKET || process.env.BATTLENET_CLIENT_ID || process.env.VIDARR_GILDRA_DEV==="1")
    return fetchItems(ids,region,token,signal,locale,nonEquipment);
  signal.throwIfAborted();
  return new Map(ids.filter(id=>facts.has(id)).map(id=>[id,structuredClone(facts.get(id))]));
}
