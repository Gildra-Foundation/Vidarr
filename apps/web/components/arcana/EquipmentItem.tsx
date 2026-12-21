"use client";
import { visualCopy } from "./visualCopy";
import { useState } from "react";
import { Shield } from "lucide-react";
import { WarcraftTooltip } from "@/components/wow/audit/WarcraftTooltip";
import { ResilientImage } from "@/components/media/ResilientImage";
import type { AuditGearDetails } from "@/lib/wow/characterAudit";
import type { ForeverRecord } from "@/lib/forever/database/contract";
import { itemQualityColors } from "@/lib/atlas/dataPalette";
import styles from "./equipment.module.css";

const ranks = ["Низкое качество","Обычный","Необычный","Редкий","Эпический","Легендарный","Артефакт","Наследуемый"];

type Props = {
  ru:boolean; slot:string; name:string; level?:number; icon?:string; href?:string;
  quality?:number; details?:AuditGearDetails; attributes?:ForeverRecord["attributes"]; required?:number;
};

export function EquipmentItem({ru,slot,name,level,icon,href,quality,details,attributes,required}:Props) {
  const [pinned,pin] = useState(false);
  const rank = details ? ranks.indexOf(details.quality) : quality;
  const color = rank===undefined ? undefined : itemQualityColors[rank as keyof typeof itemQualityColors];
  const art = <span className={styles.art} style={{borderColor:color?.frame}}>
    <ResilientImage alt="" width={42} height={42} src={icon} fallback={<Shield aria-hidden size={22}/>}/>
  </span>;
  if (!name) return <span className={styles.item}>{art}<small>{slot} · {visualCopy[ru?"ru":"en"].empty}</small></span>;
  const info = <div className={styles.tip}>
    <strong style={{color:color?.text}}>{name}</strong>
    <span>{[slot,details?.category,details?.binding].filter(Boolean).join(" · ")}</span>
    {!!level && <b>{visualCopy[ru?"ru":"en"].itemLevel} {level}</b>}
    {!!required && <span>{visualCopy[ru?"ru":"en"].requiresLevel} {required}</span>}
    {details?.weapon && <span>{details.weapon.damage} · {details.weapon.dps} DPS</span>}
    {[details?.armor,details?.primary,details?.stamina].map((line,i)=>line && <span key={i}>{line}</span>)}
    {details?.secondaries?.map((stat,i)=><span key={i}>{stat.value} {stat.label}</span>)}
    {details?.enchant?.active && <span>{details.enchant.name}</span>}
    {attributes?.map((stat,i)=><span key={i}>{stat.value} {ru ? stat.name.ru || stat.name.en : stat.name.en}</span>)}
    {href && pinned && <a href={href}>{visualCopy[ru?"ru":"en"].openItem} →</a>}
  </div>;
  return <WarcraftTooltip atlasScope block locale={ru?"ru":"en"} pinned={pinned} onPinnedClose={()=>pin(false)} content={info}>
    {tipId=><button type="button" className={styles.item} aria-haspopup="dialog" aria-expanded={pinned}
      aria-describedby={tipId} onClick={()=>pin(!pinned)}>
      {art}
      <span className={styles.copy}><small>{slot}{level?" · "+level:""}</small>
        <strong style={{color:color?.text}}>{name}</strong>
      </span>
    </button>}
  </WarcraftTooltip>;
}
