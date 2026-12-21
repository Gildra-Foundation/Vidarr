import "server-only";
import raidTooltips from "@/data/wow/forever/raid-tooltips.json";
import media from "@/data/wow/forever/picker-media.json";
import type {ForeverRecord} from "./contract";
import {foreverRecord} from "./server";

type Extra=[string,number|string|null,number|null,number|null,number|null,number|null,Record<string,number>,{speed:number;damage:string}?];
const raidIds=new Set(media.raidIds);
const extras=media.extra as unknown as Record<number,Extra>;
const local=new Set(media.local);
// WoWSims stat indices from the pinned combat catalog. Never query Retail
// for a matching numeric identity when a Forever library shard lacks it.
const en=["Strength","Agility","Stamina","Intellect","Healing power","Spell damage","Arcane damage","Fire damage","Frost damage","Holy damage","Nature damage","Shadow damage","Spell penetration","Spirit","Attack power","Ranged attack power","Feral attack power","Hit rating","Critical strike rating","Haste rating","Armor penetration","Expertise","Defense","Block rating","Block value","Dodge rating","Parry rating","Armor","Bonus armor","Health","Mana","Mana per 5 seconds","Arcane resistance","Fire resistance","Frost resistance","Nature resistance","Shadow resistance","Physical damage","Armor","Health per 5 seconds"];
const ru=["Сила","Ловкость","Выносливость","Интеллект","Сила исцеления","Урон заклинаний","Тайная магия","Огонь","Лёд","Свет","Природа","Тьма","Проникающая способность заклинаний","Дух","Сила атаки","Сила атаки дальнего боя","Сила атаки в облике зверя","Рейтинг меткости","Рейтинг критического удара","Рейтинг скорости","Пробивание брони","Мастерство","Защита","Блокирование","Показатель блока","Уклонение","Парирование","Броня","Дополнительная броня","Здоровье","Мана","Мана за 5 секунд","Сопротивление тайной магии","Сопротивление огню","Сопротивление льду","Сопротивление природе","Сопротивление тьме","Физический урон","Броня","Здоровье раз в 5 секунд"];
// Polls often show the same equipment while simulations continue. Retain
// only completed public records from this immutable build, never entire
// database shards, jobs or player state. Failed reads must stay retryable.
const recent = new Map<number, ForeverRecord>();
const maxRecords = 128;

export async function pickerRecord(id:number):Promise<ForeverRecord|null>{
  const cached = recent.get(id);
  if (cached) {
    recent.delete(id);
    recent.set(id, cached);
    return cached;
  }
  const record = await readPickerRecord(id);
  if (record) {
    recent.set(id, record);
    if (recent.size > maxRecords) recent.delete(recent.keys().next().value!);
  }
  return record;
}

async function readPickerRecord(id:number):Promise<ForeverRecord|null>{
  let record=await foreverRecord("item",id);
  const extra=extras[id];
  const raid=raidIds.has(id);
  if(extra&&(raid||!record?.icon)){
    const [name,icon,quality,level,required,slot,stats,weapon]=extra;
    const attributes=Object.entries(stats).flatMap(([k,value])=>en[+k]&&value?[{name:{en:en[+k],ru:ru[+k]},value}]:[]);
    record={edition:"forever",build:media.catalog,type:"item",id,name:{en:name},relations:[],
      quality:quality??undefined,level:level??undefined,requiredLevel:required??undefined,slotId:slot??undefined,
      attributes,
      ...record,...(raid?{build:media.raidRevision,level:level??undefined,attributes}:{}),
      facts:{...record?.facts,...weapon},icon:typeof icon==="number"?icon:undefined,localIcon:typeof icon==="string"?icon:undefined};
  }
  const description=raidTooltips[String(id) as keyof typeof raidTooltips];
  if(record&&description)record={...record,description};
  if(record?.icon&&local.has(record.icon))return {...record,localIcon:"/images/wow/forever/icons/"+record.icon+".webp"};
  return record;
}
