import "server-only";
import {randomUUID} from "node:crypto";
import {farmArchive} from "../gearFarm/archive";
import {parseAuctionGearEncounter} from "../auctionGearScenarios";
import {missingGenerator,parseCombatPolicy,supportedPolicy,type CombatLibrary,type CombatProfile} from "./combatPolicy";

function invalid():never {throw new Error("invalid_profile");}

export function combatStore(owner:string, edition:unknown, character:unknown, spec:unknown) {
  if(!owner || (edition!=="forever" && edition!=="retail") || !supportedPolicy(edition,spec) ||
    typeof character!=="string" || !character.trim() || character.length>200) invalid();
  const archive=farmArchive(owner,"combat-profiles-v1");
  if(!archive)throw new Error("storage_unavailable");
  const scope=JSON.stringify([edition,character,spec]);
  // One bounded, locked collection per owner. The client never supplies a path or owner.
  function readAll():Record<string,CombatLibrary> {return archive!.read()??{};}
  function current(data:Record<string,CombatLibrary>):CombatLibrary {
    return data[scope]??{revision:"",profiles:[]};
  }
  return {
    read:()=>current(readAll()),
    change(input:Record<string,unknown>) {
      return archive.exclusive(()=>{
        const data=readAll(), previous=current(data);
        if(input.revision!==previous.revision)return {...previous,conflict:true};
        const profiles=[...previous.profiles];
        const index=profiles.findIndex(p=>p.id===input.id);
        if(input.id!==undefined && index<0) invalid();
        if(input.action==="delete"){
          if(index<0)invalid();
          profiles.splice(index,1);
        } else if(input.action==="save") {
          if(typeof input.name!=="string" || !input.name.trim() || input.name.length>48 ||
            profiles.some((p,i)=>i!==index && p.name===String(input.name).trim()))invalid();
          const item:CombatProfile={id:profiles[index]?.id??randomUUID(), name:input.name.trim()};
          if(input.combatPolicy!==undefined)item.combatPolicy=parseCombatPolicy(input.combatPolicy,edition);
          if(item.combatPolicy&&(item.combatPolicy.spec!==spec||missingGenerator(item.combatPolicy)))invalid();
          if(input.encounter!==undefined){
            if(!input.encounter || typeof input.encounter!=="object" || Array.isArray(input.encounter) || "combatPolicy" in input.encounter)invalid();
            item.encounter=parseAuctionGearEncounter(input.encounter);
          }
          if(index<0)profiles.push(item);
          else profiles[index]=item;
        } else invalid();
        const value={revision:randomUUID(),profiles};
        data[scope]=value;
        if(profiles.length>24 || Object.keys(data).length>128 ||
           Object.values(data).reduce((n,v)=>n+v.profiles.length,0)>256)invalid();
        if(!archive.save(data))throw new Error("storage_unavailable");
        return value;
      });
    }
  };
}
