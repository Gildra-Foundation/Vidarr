import type {InventoryExport} from "../gear/simcImport";

// The addon's first line uses local wall time to the minute, with no UTC
// offset. The game region and server timezone don't tell us that offset.
export function exportMinute(text:string, profile:Pick<InventoryExport,"name"|"region">, timeZone?:string) {
  if(!timeZone||timeZone.length>80)return;
  const header=text.trimStart().split(/\r?\n/,1)[0];
  const prefix="# "+profile.name+" - ";
  if(!header.startsWith(prefix))return;
  const stamp=header.slice(prefix.length).match(/^(?:.{1,120} - )?(\d{4}-\d\d-\d\d) (\d\d:\d\d) - ([a-z]{2})(?:\/.+)?$/i);
  if(!stamp||stamp[3].toLowerCase()!==profile.region.toLowerCase())return;
  const local=Date.parse(stamp[1]+"T"+stamp[2]+":00Z");
  if(!Number.isFinite(local)||new Date(local).toISOString().slice(0,16)!==stamp[1]+"T"+stamp[2])return;
  let clock:Intl.DateTimeFormat;
  try {
    clock=new Intl.DateTimeFormat("en-GB",{timeZone,hourCycle:"h23",year:"numeric",month:"2-digit",
      day:"2-digit",hour:"2-digit",minute:"2-digit"});
  }catch{return;}
  const wall=(ms:number)=>{
    const part=Object.fromEntries(clock.formatToParts(ms).map(p=>[p.type,p.value]));
    return Date.UTC(+part.year,+part.month-1,+part.day,+part.hour,+part.minute);
  };
  // Check both sides of a clock change. A missing or ambiguous local
  // minute cannot establish which week owns the reward.
  const day=86400000;
  const candidates=new Set([local-day,local,local+day].map(t=>local-(wall(t)-t)));
  const matches=[...candidates].filter(t=>wall(t)===local);
  if(matches.length===1)return matches[0];
}

export function requireVaultWeek(inventory:Pick<InventoryExport,"exportedAt"|"importedAt">,
  week:{startAt?:number;resetAt?:string}|undefined,now:number) {
  const {exportedAt,importedAt}=inventory;
  const start=week?.startAt,end=Date.parse(week?.resetAt??"");
  if(typeof exportedAt!=="number"||typeof importedAt!=="number"||typeof start!=="number"||
    ![exportedAt,importedAt,start,end,now].every(Number.isSafeInteger)||
    exportedAt<start||exportedAt>importedAt||importedAt>now||now>=end)
    throw new Error("vault_week_unverified");
}
