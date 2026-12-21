import {readFileSync} from "node:fs";
import {gunzipSync} from "node:zlib";
import {createHash} from "node:crypto";
import {auctionApplicationToken} from "@/lib/wow/auctionBrowserData.ts";
import {getBattleNetSimulationSnapshot as liveSnapshot} from "@/lib/wow/battleNetCharacterDetails.ts";
import {getCharacterAuctionMarket as liveMarket} from "@/lib/wow/auctionMarketProvider.ts";
import {characterSlug} from "@/lib/wow/characterSlug";
import {talentSpecThemes} from "@/lib/talentSpecThemes";
import {toCharacterAuditSnapshot} from "@/lib/wow/battleNetAuditSnapshot";
import {parseAuctionOffers} from "@/lib/wow/auctionMarket";
import {prepareGearMarket} from "@/lib/wow/auctionGearCore";
export * from "@/lib/wow/battleNetCharacters.ts";
export * from "@/lib/wow/battleNetCharacterDetails.ts";
export * from "@/lib/wow/auctionBrowserData.ts";

export function readJSON(path){
  const bytes=readFileSync(path);
  return JSON.parse((bytes[0]===31 && bytes[1]===139 ? gunzipSync(bytes) : bytes).toString());
}

const characters=new Map();
export function exportCharacter(slug){
  const entry=characters.get(slug);
  if(entry)return {region:entry.character.region,armory:entry.armory};
}
export async function importCharacter(body){
  let {armory,region=body.character?.region??"eu",realm,name}=body;
  if(!["eu","us","kr","tw"].includes(region)) throw Error("Неверный регион");
  if(!armory){
    if(!/^[\p{L}\d'-]{1,80}$/u.test(realm||"") || !/^[\p{L}]{2,24}$/u.test(name||""))
      throw Error("Проверьте имя и slug мира");
    realm=realm.trim().toLowerCase();
    armory=await liveSnapshot(await auctionApplicationToken(),{region,realm:{slug:realm},name},undefined,{professions:true});
  }
  const p=armory.profile;
  const theme=talentSpecThemes.find(t=>t.specId===armory.activeSpecializationId);
  if(!theme || !p?.id || !p.realm?.slug || !p.name || p.id!==armory.equipment?.character?.id ||
    !armory.activeTalentLoadout || !armory.specializations || !armory.equipment.equipped_items?.length)
    throw Error("Нужен снимок Battle.net с профилем, активными талантами и экипировкой");
  const character={id:p.id,region,name:p.name,realm:p.realm,level:p.level,playableClass:p.character_class??p.playable_class,
    playableRace:p.race??p.playable_race,faction:p.faction,gender:p.gender,accountId:0,armoryUrl:"",
    specialization:theme.specName,itemLevel:p.equipped_item_level};
  if(character.playableClass?.id!==theme.classId || !character.playableRace || !character.faction)
    throw Error("Проверьте класс, расу и фракцию персонажа");
  const details={character,activeSpec:theme.specName,averageItemLevel:p.average_item_level,equippedItemLevel:p.equipped_item_level,
    activeTalentLoadout:armory.activeTalentLoadout,activeHeroTalentTreeId:armory.activeHeroTalentTreeId,
    stats:[],modelItems:[],customizations:[],recommendations:[],updatedAt:new Date().toISOString(),
    equipment:armory.equipment.equipped_items.map(i=>({id:i.item.id,slot:i.slot.name,slotType:i.slot.type,name:i.name,
      itemLevel:i.level?.value,quality:i.quality?.type??"",stats:i.stats?.map(s=>s.display?.display_string).filter(Boolean)??[],
      enchantments:i.enchantments?.map(e=>e.display_string).filter(Boolean)??[],
      sockets:i.sockets?.map(s=>({filled:!!s.item,label:s.display_string||""}))??[]}))};
  const snapshot=toCharacterAuditSnapshot(details);
  const slug=characterSlug(character);
  const entry={character,details,armory,snapshot,offline:!!body.armory};
  characters.set(slug,entry);
  return snapshot;
}
export async function getBattleNetCharacterBySlug(_token,_lang,slug){
  return characters.get(slug)?.character;
}
export async function getBattleNetCharacterDetails(_token,c){
  return characters.get(characterSlug(c)).details;
}
export async function getBattleNetSimulationSnapshot(_token,c,signal,options){
  const entry=characters.get(characterSlug(c));
  if(!entry) throw Error("character_not_found");
  if(entry.offline) return structuredClone(entry.armory);
  return liveSnapshot(await auctionApplicationToken(),c,signal,options);
}
export function equipmentFor(url){
  const match=url.pathname.match(/^\/profile\/wow\/character\/([^/]+)\/([^/]+)\/equipment$/);
  if(!match) return;
  const entry=characters.get([url.hostname.split(".")[0],decodeURIComponent(match[1]),match[2]].join("--"));
  if(entry?.offline) return entry.armory.equipment;
}
const file=process.env.VIDARR_MARKET;
let market;
const prices=new Map();
if(file){
  const raw=readJSON(file);
  const offers=parseAuctionOffers(raw);
  prepareGearMarket(offers);
  // A local scenario clock keeps the original source date separate from live prices.
  const now=new Date().toISOString();
  market={id:createHash("sha256").update(JSON.stringify(offers)).digest("hex"),
    connectedRealmId:raw.connectedRealmId??Number(raw.connected_realm?.href?.match(/connected-realm\/(\d+)/)?.[1]??1),
    sourceUpdatedAt:now,fetchedAt:now,offers};
  Object.defineProperty(market,"byAuctionId",{value:new Map(offers.map(o=>[o.auctionId,o]))});
  for(const row of raw.commodities?.auctions??(Array.isArray(raw.commodities)?raw.commodities:[])){
    if(!row.unit_price || !row.item?.id) continue;
    if(!prices.has(row.item.id)) prices.set(row.item.id,new Map());
    const ladder=prices.get(row.item.id);
    ladder.set(row.unit_price,(ladder.get(row.unit_price)??0)+row.quantity);
  }
}
export async function getCharacterAuctionMarket(c,_token,options){
  if(!market) return liveMarket(c,await auctionApplicationToken(),options);
  const result={...market,region:c.region};
  Object.defineProperty(result,"byAuctionId",{value:market.byAuctionId});
  return result;
}
import {exactCommodityPrices as livePrices} from "@/lib/wow/auctionBrowserData.ts";
export async function exactCommodityPrices(region,ids,options){
  if(!market) return livePrices(region,ids,options);
  if(!prices.size) throw Error("commodity_market_unavailable");
  const result={};
  for(const id of ids) if(prices.has(id)) result[id]={ladder:[...prices.get(id)].sort((a,b)=>a[0]-b[0])};
  return {prices:result,sourceUpdatedAt:market.sourceUpdatedAt,fetchedAt:market.fetchedAt};
}
export const initial=process.env.VIDARR_CHARACTER ? readJSON(process.env.VIDARR_CHARACTER) : null;
export const marketSize=market?.offers.length;
