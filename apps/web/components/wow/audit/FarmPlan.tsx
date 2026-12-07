"use client";

import { useId } from "react";
import { AtlasValyroSelect } from "@gildra/atlas-ui/AtlasValyroSelect";
import type { GearFarmResult, GearFarmSettings } from "@/lib/wow/gearFarm/types";
import { auctionFormats, formatGold } from "./auctionFormat";
import { upgradeSlotName } from "./characterUpgradesCopy";
import { GearPlannerItem } from "./GearPlannerItem";
import styles from "./gearFarmPlanner.module.css";
import tools from "./characterTools.module.css";

type Controls = { settings: GearFarmSettings; ru: boolean; change: (next: GearFarmSettings) => void };
export function FarmObjective({settings, ru, change}: Controls) {
  const id = useId();
  return <div className={tools.field}>
    <label htmlFor={id}>{ru ? "Цель" : "Goal"}</label>
    <AtlasValyroSelect native id={id} value={settings.objective ?? "efficient"} options={[
      {value:"efficient", label:ru ? "Эффективный фарм" : "Efficient farming"},
      {value:"dps", label:ru ? "Макс. DPS" : "Max DPS"},
    ]} onValueChange={objective => change({...settings, objective: objective as GearFarmSettings["objective"]})} />
  </div>;
}

export function FarmOptions({settings, ru, change, invalid, setInvalid}: Controls & {invalid: boolean; setInvalid: (invalid: boolean) => void}) {
  const id = useId();
  const combined = settings.sources === "combined", enhanced = settings.enhancementMode === "enhanced";
  const paid = combined || enhanced;
  const toggle = (both: boolean, extras: boolean) => {
    if (!both && !extras) setInvalid(false);
    change({ ...settings, sources: both ? "combined" : "loot", enhancementMode: extras ? "enhanced" : "equipment",
      budgetGold: both || extras ? settings.budgetGold ?? 10000 : undefined });
  };
  return <details className={styles.moreTargets} data-farm-options>
    <summary>{[combined ? (ru ? "Добыча + рынок" : "Loot + market") : (ru ? "Только добыча" : "Loot only"),
      settings.scenario === "aoe" ? "AoE" : settings.scenario === "execute" ? (ru ? "Добивание" : "Execute") : (ru ? "Одна цель" : "Single target"),
      settings.mode === "full" ? (ru ? "Полный подбор" : "Full search") : (ru ? "Быстрый подбор" : "Quick search"),
      enhanced ? (ru ? "Чары и камни" : "Enchants and gems") : "", paid ? formatGold(settings.budgetGold! * 10000, ru ? "ru" : "en") : ""].filter(Boolean).join(" · ")}</summary>
    <div className={tools.fields}>
      <div className={tools.field}><label htmlFor={id+"-sources"}>{ru ? "Источники" : "Sources"}</label>
        <AtlasValyroSelect native id={id+"-sources"} value={settings.sources ?? "loot"} options={[
          {value:"loot",label:ru ? "Только добыча" : "Loot only"}, {value:"combined",label:ru ? "Добыча + рынок" : "Loot + market"},
        ]} onValueChange={value => toggle(value === "combined",enhanced)} /></div>
      <div className={tools.field}><label htmlFor={id+"-scenario"}>{ru ? "Бой" : "Encounter"}</label>
        <AtlasValyroSelect native id={id+"-scenario"} value={settings.scenario ?? "single-target"} options={[
          {value:"single-target",label:ru ? "Одна цель" : "Single target"}, {value:"aoe",label:ru ? "AoE · 5 целей" : "AoE · 5 targets"},
          {value:"execute",label:ru ? "Добивание" : "Execute"},
        ]} onValueChange={value => change({...settings,scenario:value as GearFarmSettings["scenario"]})} /></div>
      <div className={tools.field}><label htmlFor={id+"-mode"}>{ru ? "Подбор" : "Search"}</label>
        <AtlasValyroSelect native id={id+"-mode"} value={settings.mode ?? "quick"} options={[
          {value:"quick",label:ru ? "Быстрый" : "Quick"}, {value:"full",label:ru ? "Полный" : "Full"},
        ]} onValueChange={value => change({...settings,mode:value as GearFarmSettings["mode"]})} /></div>
      {paid && <div className={tools.field}><label htmlFor={id+"-budget"}>{ru ? "Бюджет в золоте" : "Gold budget"}</label>
        <input id={id+"-budget"} type="number" min="1" max="10000000" step="1" inputMode="numeric" required
          aria-invalid={invalid} defaultValue={settings.budgetGold} onChange={event => {
            const field = event.currentTarget;
            setInvalid(!field.validity.valid);
            if (field.validity.valid) change({...settings,budgetGold:field.valueAsNumber});
          }} />
        {invalid && <span role="alert">{ru ? "От 1 до 10 000 000 золотых" : "Enter 1 to 10,000,000 gold"}</span>}</div>}
    </div>
    <label className={styles.enhance}><input type="checkbox" checked={enhanced} onChange={event => toggle(combined,event.target.checked)} />
      {ru ? "Подобрать чары и камни" : "Include enchants and gems"}</label>
  </details>;
}

export function FarmRoute({result, ru}: {result: GearFarmResult; ru: boolean}) {
  const {plan, market, enhancementStatus} = result;
  const lang = ru ? "ru" : "en";
  const places = new Map(result.activities.map(a => [a.id, a.name]));
  const stops = [...(plan?.route ?? []), ...(plan?.costCopper ? ["auction"] : [])];
  return <>
    {market && <span className={tools.status}>{market.status === "available"
      ? (ru ? `Рынок · проверено вариантов в бою ${market.measured} из ${market.variants}` : `Market · ${market.measured} of ${market.variants} variants simulated`)
      : (ru ? "Рынок недоступен. Проверили только добычу." : "Market unavailable. Only loot was checked.")}</span>}
    {enhancementStatus && enhancementStatus !== "applied" && <span className={tools.status}>{enhancementStatus === "unavailable"
      ? (ru ? "Не удалось проверить чары и камни." : "Could not verify enchants and gems.")
      : (ru ? "В рамках бюджета улучшений от чар и камней не найдено." : "No better enchant or gem setup found within budget.")}</span>}
    {plan && <section className={styles.route} data-farm-plan>
      <div className={tools.head}>
        <h4>{ru ? "Комплект" : "Loadout"} · <strong>{auctionFormats[lang].signed.format(plan.deltaDps)} DPS</strong></h4>
        <span>{plan.costCopper ? formatGold(plan.costCopper, lang) : (ru ? "Без покупок" : "No purchases")}</span>
      </div>
      <ol>{stops.map(id => <li key={id}>
        <span>{id === "auction" ? (ru ? "Рынок" : "Market") : places.get(id)}</span>
        <div className={tools.actions}>{plan.items.filter(item => item.activityId === id).map(({target, priceCopper}) =>
          <GearPlannerItem key={target.slotType} item={{...target, source: priceCopper ? formatGold(priceCopper,lang) : target.source}} locale={lang} compact />)}
          {id === "auction" && plan.consumables?.map(c => <span key={c.itemId}>{c.quantity} × {c.name ?? `#${c.itemId}`} · {formatGold(c.priceCopper,lang)}</span>)}
        </div>
      </li>)}</ol>
      {plan.enhancements?.map(e => <div key={e.slotType}>{[upgradeSlotName(e.slotType,ru),e.enchant,...e.gems].filter(Boolean).join(" · ")}</div>)}
      <small>{result.settings?.objective === "dps" ? (ru ? "Лучший DPS среди проверенных комплектов" : "Highest DPS among tested sets")
        : (ru ? "Лучший прирост DPS на локацию среди проверенных комплектов" : "Best DPS gain per stop among tested sets")}</small>
    </section>}
  </>;
}
