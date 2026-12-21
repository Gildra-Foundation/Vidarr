"use client";

import {rankRoleTargets,supportsRoleRoute} from "@/lib/wow/gearFarm/role";
import {HealingReadings} from "./HealingReadings";
import {TankReadings} from "./TankReadings";
import {FarmTodo,ItemActions,useFarmChecks} from "./FarmActions";
import {expense} from "./FarmResources";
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

export function FarmOptions({settings, ru, change, invalid, setInvalid, roleStats}: Controls & {roleStats?:boolean; invalid: boolean; setInvalid: (invalid: boolean) => void}) {
  const id = useId();
  const combined = settings.sources === "combined", enhanced = settings.enhancementMode === "enhanced";
  const paid = combined || enhanced;
  const toggle = (both: boolean, extras: boolean) => {
    if (!both && !extras) setInvalid(false);
    change({ ...settings, vault:undefined, sources: both ? "combined" : "loot", enhancementMode: extras ? "enhanced" : "equipment",
      budgetGold: both || extras ? settings.budgetGold ?? 10000 : undefined });
  };
  return <details className={styles.moreTargets} data-farm-options>
    <summary>{[settings.vault ? (ru?"Великое хранилище":"Great Vault") : combined ? (ru ? "Добыча + рынок" : "Loot + market") : (ru ? "Только добыча" : "Loot only"),
      roleStats ? "" : settings.scenario === "aoe" ? "AoE" : settings.scenario === "execute" ? (ru ? "Жажда крови при 20% здоровья цели" : "Bloodlust at 20% health") : (ru ? "Одна цель" : "Single target"),
      roleStats ? "" : settings.mode === "full" ? (ru ? "Полный подбор" : "Full search") : (ru ? "Быстрый подбор" : "Quick search"),
      enhanced ? (ru ? "Чары и камни" : "Enchants and gems") : "", paid ? formatGold(settings.budgetGold! * 10000, ru ? "ru" : "en") : ""].filter(Boolean).join(" · ")}</summary>
    <div className={tools.fields}>
      <div className={tools.field}><label htmlFor={id+"-sources"}>{ru ? "Источники" : "Sources"}</label>
        <AtlasValyroSelect native id={id+"-sources"} value={settings.vault ? "vault" : settings.sources ?? "loot"} options={[
          {value:"loot",label:ru ? "Только добыча" : "Loot only"}, ...(roleStats ? [] : [{value:"combined",label:ru ? "Добыча + рынок" : "Loot + market"}]),
          {value:"vault",label:ru?"Великое хранилище":"Great Vault"},
        ]} onValueChange={value => {
          if (value !== "vault") return toggle(value === "combined",enhanced);
          setInvalid(false);
          change({...settings,vault:true,sources:undefined,enhancementMode:undefined,budgetGold:undefined,thisWeek:undefined,
            excludedSources:undefined,dungeonDifficulty:"mythic-plus",mythicKeyLevel:settings.mythicKeyLevel ?? 2});
        }} /></div>
      {!roleStats && <><div className={tools.field}><label htmlFor={id+"-scenario"}>{ru ? "Бой" : "Encounter"}</label>
        <AtlasValyroSelect native id={id+"-scenario"} value={settings.scenario ?? "single-target"} options={[
          {value:"single-target",label:ru ? "Одна цель" : "Single target"}, {value:"aoe",label:ru ? "AoE · 5 целей" : "AoE · 5 targets"},
          {value:"execute",label:ru ? "Жажда крови при 20% здоровья цели" : "Bloodlust at 20% health"},
        ]} onValueChange={value => change({...settings,targets:undefined,fightLengthSeconds:undefined,scenario:value as GearFarmSettings["scenario"]})} /></div>
      <div className={tools.field}><label htmlFor={id+"-mode"}>{ru ? "Подбор" : "Search"}</label>
        <AtlasValyroSelect native id={id+"-mode"} value={settings.mode ?? "quick"} options={[
          {value:"quick",label:ru ? "Быстрый" : "Quick"}, {value:"full",label:ru ? "Полный" : "Full"},
        ]} onValueChange={value => change({...settings,mode:value as GearFarmSettings["mode"]})} /></div>
      </>}
      {paid && <div className={tools.field}><label htmlFor={id+"-budget"}>{ru ? "Бюджет в золоте" : "Gold budget"}</label>
        <input id={id+"-budget"} type="number" min="1" max="10000000" step="1" inputMode="numeric" required
          aria-invalid={invalid} defaultValue={settings.budgetGold} onChange={event => {
            const field = event.currentTarget;
            setInvalid(!field.validity.valid);
            if (field.validity.valid) change({...settings,budgetGold:field.valueAsNumber});
          }} />
        {invalid && <span role="alert">{ru ? "От 1 до 10 000 000 золотых" : "Enter 1 to 10,000,000 gold"}</span>}</div>}
    </div>
    {!settings.vault && !roleStats && <label className={styles.enhance}><input type="checkbox" checked={enhanced} onChange={event => toggle(combined,event.target.checked)} />
      {ru ? "Подобрать чары и камни" : "Include enchants and gems"}</label>}
  </details>;
}

export function FarmRoute({result, ru, exclude, choice, profile}: {
  profile:string; result: GearFarmResult; ru: boolean; exclude?: (id:number)=>void; choice?: "cheap"|"fast"|"dps";
}) {
  const checks=useFarmChecks(profile);
  const {plan, market, enhancementStatus} = result;
  const lang = ru ? "ru" : "en";
  const places = new Map(result.activities.map(a => [a.id, a.name]));
  const remove = (id:number, name:string) => exclude && <button className={tools.quiet} type="button" onClick={()=>exclude(id)}
    aria-label={(ru?"Исключить и пересчитать ":"Exclude and recalculate ")+name}>{ru?"Не хочу фармить":"Skip item"}</button>;
  if (result.role) {
    const tank = result.role === "tank";
    const metric = tank ? (ru?"Выносливость":"Stamina") : (ru?"Интеллект":"Intellect");
    const rows = result.activities.flatMap(a=>a.targets.filter(t=>t.roleGain).map(t=>({a,t})))
      .sort((x,y)=>rankRoleTargets(x.t,y.t));
    const modeled=rows.some(row=>row.t.roleGain?.model);
    const top = rows.filter(({t},i)=>rows.findIndex(r=>r.t.slotType===t.slotType)===i);
    const signed = auctionFormats[lang].signed;
    const spells:Record<number,string>={361509:ru?"Живое пламя":"Living Flame",19750:ru?"Вспышка Света":"Flash of Light",
      116670:ru?"Оживить":"Vivify",8936:ru?"Восстановление":"Regrowth",8004:ru?"Исцеляющий всплеск":"Healing Surge",2061:ru?"Быстрое исцеление":"Flash Heal"};
    const spell=spells[top[0]?.t.roleGain?.model?.spell??0];
    return <section className={styles.route} data-farm-role={result.role}>
      <h4>{metric} · {ru?"Замены по одному слоту":"Single-slot comparisons"}</h4>
      {(result.settings?.charges || rows.some(({t})=>t.upgrade)) ? <small>{ru?"Каждая замена рассчитана отдельно с полным запасом ресурсов.":"Each swap is evaluated separately with the full resource balance."}</small> : null}
      {modeled ? <small>{tank
        ? (ru?"Эффективное здоровье против магии. Учтены запас здоровья и универсальность, без защитных способностей.":"Magic effective health from health and versatility, excluding defensive cooldowns.")
        : [spell,ru?"Прямое лечение в секунду с учётом скорости, критов и универсальности. Без талантов, эффектов и избыточного лечения.":"Direct healing per second with haste, crit and versatility. Excludes talents, effects and overhealing."].join(" · ")}</small> :
      <small>{tank&&top.some(({t})=>t.tank?.length)
        ? (ru?"Сортировка по выносливости. Урон по танку показан отдельно.":"Ranked by stamina. Damage taken is shown separately.")
        : (ru?"По доступной добыче. Эффекты, бонусы сета, лечение и снижение урона не оценивались.":"Verified loot stats only. Effects, set bonuses, healing and mitigation were not modeled.")}</small>}
      <FarmTodo result={result} ru={ru} checks={checks}/>
      {!top.length && <span>{ru?"Прироста по проверенным предметам нет":"No gain among verified items"}</span>}
      <ol>{top.map(({t,a})=><li key={t.slotType}>
        <span>{upgradeSlotName(t.slotType,ru)} · {a.name} · {t.encounterName}{t.tokenName && " · "+t.tokenName}{expense(t,ru) && " · "+expense(t,ru)}</span>
        <div className={styles.steps}><div className={styles.step}>
          {t.currentItem && <><GearPlannerItem item={t.currentItem} locale={lang} compact/> → </>}
          <GearPlannerItem item={t} locale={lang} compact/><strong data-healing-limited={!tank&&!supportsRoleRoute(t)||undefined} data-tank-limited={tank&&!supportsRoleRoute(t)||undefined}>{t.roleGain!.model ? <>≈ {Math.round(t.roleGain!.model.before)} → {Math.round(t.roleGain!.model.after)} {tank?"EHP":"HPS"} · {signed.format(t.roleGain!.model.percent)}%</> : <>+{t.roleGain!.gain} · {metric}</>}</strong>
          {tank&&!supportsRoleRoute(t)&&<small data-tank-excluded>{ru?"Только сравнение · вне маршрута":"Comparison only · excluded from route"}</small>}
          <ItemActions result={result} target={t} source={a.id} checks={checks} ru={ru}/>{remove(t.itemId,t.name)}
        </div><small>{metric+" "+signed.format(t.roleGain!.gain)+" · "}{(ru?["Скорость","Искусность","Универсальность","Крит"]:["Haste","Mastery","Versatility","Crit"])
          .map((label,i)=>label+" "+signed.format([t.roleGain!.haste,t.roleGain!.mastery,t.roleGain!.versatility,t.roleGain!.crit][i])).join(" · ")}</small>{tank?<TankReadings trials={t.tank} ru={ru}/>:<HealingReadings model={t.roleGain!.model} mastery={t.roleGain!.mastery} ru={ru}/>}</div>
      </li>)}</ol>
    </section>;
  }
  const stops = [...(plan?.route ?? []), ...(plan?.costCopper ? ["auction"] : [])];
  return <>
    {!!result.removedPlans && <span className={tools.status}>{ru?"Убраны комплекты с неподтверждённой ценой или наличием":"Removed sets with unavailable or unconfirmed prices"} · {result.removedPlans}</span>}
    {market && <span className={tools.status}>{market.status === "available"
      ? (ru ? `Рынок · проверено вариантов в бою ${market.measured} из ${market.variants}` : `Market · ${market.measured} of ${market.variants} variants simulated`)
      : (ru ? "Рынок недоступен. Проверили только добычу." : "Market unavailable. Only loot was checked.")}</span>}
    {enhancementStatus && enhancementStatus !== "applied" && <span className={tools.status}>{enhancementStatus === "unavailable"
      ? (ru ? "Не удалось проверить чары и камни." : "Could not verify enchants and gems.")
      : (ru ? "В рамках бюджета улучшений от чар и камней не найдено." : "No better enchant or gem setup found within budget.")}</span>}
    {plan && <section className={styles.route} data-farm-plan>
      <div className={tools.head}>
        <h4>{result.inventory?.vault?(ru?"Выбор из хранилища":"Vault choice"):result.settings?.vault ? (ru?"Возможная награда":"Potential reward") : (ru ? "Комплект" : "Loadout")} · <strong>{auctionFormats[lang].signed.format(plan.deltaDps)} DPS</strong></h4>
        <span>{plan.costCopper ? formatGold(plan.costCopper, lang) : (ru ? "Без покупок" : "No purchases")}</span>
      </div>
      <FarmTodo result={result} ru={ru} checks={checks}/>
      {plan.tier&&<p data-tier-change>{ru?"Сезонный комплект":"Season tier"} · {plan.tier.before} → {plan.tier.after} · {plan.tier.crossed.join(" / ")}
        {ru?" предмета":" pieces"} · {plan.tier.effect?(Math.abs(plan.tier.effect.delta)>plan.tier.effect.margin?
          (ru?"Вклад бонусов ":"Set contribution ")+auctionFormats[lang].signed.format(plan.tier.effect.delta)+" DPS":
          ru?"Вклад бонусов в пределах погрешности":"Set effect within error"):ru?"Нет контрольного замера":"Control unavailable"}</p>}
      {plan.comparisons && <div className={styles.filters} data-farm-compare>
        {(["single-target","aoe"] as const).map(s=>{
          const comparison=plan.comparisons?.[s];
          return <span key={s}>{s==="aoe"?(ru?"5 целей":"5 targets"):(ru?"1 цель":"1 target")} · {comparison
            ? comparison.significant ? auctionFormats[lang].signed.format(comparison.deltaDps)+" DPS" : ru?"В пределах погрешности":"Within error"
            : ru?"Нет замера":"Unavailable"}</span>;
        })}
      </div>}
      {plan.costCopper > 0 && <small>{ru?"Цены на момент расчёта. Перед покупкой обнови поиск.":"Prices at calculation time. Refresh before buying."}</small>}
      <ol>{stops.map(id => <li key={id}>
        <span>{id === "auction" ? (ru ? "Рынок" : "Market") : places.get(id)}</span>
        <div className={styles.steps}>{plan.items.filter(item => item.activityId === id)
          .sort((a,b)=>a.target.encounterId-b.target.encounterId).map(({target,priceCopper}) =>
          <div className={styles.step} key={target.slotType}>
            <GearPlannerItem item={{...target, source: priceCopper ? formatGold(priceCopper,lang) : target.source}} locale={lang} compact />
            <span>{[upgradeSlotName(target.slotType,ru),priceCopper ? formatGold(priceCopper,lang) : target.encounterName,
              target.tokenName ? (ru?"Обменять ":"Exchange ")+target.tokenName : "",expense(target,ru)].filter(Boolean).join(" · ")}</span>
            {id!=="inventory" && <ItemActions result={result} target={target} source={id} checks={checks} ru={ru}/>}
            {remove(target.itemId,target.name)}
          </div>)}
          {id === "auction" && plan.consumables?.map(c => <div key={c.itemId}>{c.quantity} × {c.name ?? `#${c.itemId}`} · {formatGold(c.priceCopper,lang)}</div>)}
        </div>
      </li>)}</ol>
      {plan.enhancements?.map(e => <div key={e.slotType}>{[upgradeSlotName(e.slotType,ru),e.enchant,...e.gems].filter(Boolean).join(" · ")}</div>)}
      <small>{choice === "cheap" ? (ru?"Минимальная цена среди проверенных улучшений":"Lowest cost among tested upgrades")
        : choice === "fast" ? (ru?"Меньше локаций, рынок считается одной остановкой":"Fewest stops, market counts as one")
        : choice === "dps" || result.settings?.objective === "dps" ? (ru ? "Лучший DPS среди проверенных комплектов" : "Highest DPS among tested sets")
        : (ru ? "Лучший прирост DPS на локацию среди проверенных комплектов" : "Best DPS gain per stop among tested sets")}</small>
    </section>}
  </>;
}
