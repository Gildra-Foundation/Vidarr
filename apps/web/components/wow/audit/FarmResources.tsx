import { resourceKeys, type Resources } from "@/lib/wow/gearFarm/resources";
import type {FarmTarget,GearFarmSettings} from "@/lib/wow/gearFarm/types";
import styles from "./gearFarmPlanner.module.css";
import tools from "./characterTools.module.css";
const labels={
  ru:{veteran:"Ветеран",champion:"Защитник",hero:"Герой",myth:"Легенда",charges:"Заряды катализатора"},
  en:{veteran:"Veteran",champion:"Champion",hero:"Hero",myth:"Myth",charges:"Catalyst charges"}
};
export function expense(t:FarmTarget,ru:boolean) {
  const u=t.upgrade;
  return [t.catalyst && (ru?"Катализатор · ":"Catalyst · ")+t.catalyst.name,
    u && [u.from+" → "+t.itemLevel, (u.baseCost?u.baseCost+" → ":"")+u.cost+" "+(ru?"гербов":"crests")+" · "+labels[ru?"ru":"en"][u.crest]+(u.npc?(ru?" · Цена NPC":" · NPC price"):"")].join(" · ")].filter(Boolean).join(" · ");
}
export function FarmResources({settings,change,ru,disabled}:{
  settings:GearFarmSettings;change:(s:GearFarmSettings)=>void;ru:boolean;disabled:boolean;
}) {
  const labelsFor=labels[ru?"ru":"en"];
  const active=resourceKeys.filter(k=>settings[k]).map(k=>labelsFor[k]+" "+settings[k]).join(" · ");
  return <details className={styles.moreTargets} data-farm-resources>
    <summary>{ru?"Гербы и катализатор":"Crests and Catalyst"}{active && " · "+active}</summary>
    <div className={tools.fields}>{resourceKeys.map(k=><label key={k} className={tools.field}>
      {labelsFor[k]}<input type="number" inputMode="numeric" min={0} max={k==="charges"?8:9999} placeholder="0" disabled={disabled}
        value={settings[k]??""} onChange={event=>{
          const v=event.target;
          if(v.validity.valid)change({...settings,[k]:v.value?Number(v.value):undefined} satisfies Resources & GearFarmSettings);
        }}/></label>)}</div>
    <small>{settings.importId?(ru?"Цены NPC действуют только для своих предметов из экспорта. Для остальных учитываем пороги персонажа.":"NPC prices apply only to the exported copies. Other items use character thresholds."):ru?"Укажи доступный запас. Стоимость без персональных скидок.":"Enter your available balance. Costs exclude personal discounts."}</small>
  </details>;
}
