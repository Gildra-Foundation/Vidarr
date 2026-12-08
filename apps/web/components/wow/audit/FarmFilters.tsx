import { requestedFarmRules } from "@/lib/wow/gearFarm/rules";
import type { GearFarmSettings } from "@/lib/wow/gearFarm/types";
import styles from "./gearFarmPlanner.module.css";
import tools from "./characterTools.module.css";

// Season 2 journal names, paired by slug/encounter ID in both locales.
const names: Record<string,string> = {
"windrunner-spire":"Шпили Ветрокрылых",
"murder-row":"Закоулок душегубов",
"maisara-caverns":"Пещеры Маисара",
"the-blinding-vale":"Слепящая долина",
"den-of-nalorakk":"Берлога Налоракка",
"magisters-terrace":"Терраса Магистров",
"nexus-point-xenas":"Узел Нексуса Зенас",
"voidscar-arena":"Арена Шрама Бездны",
"altar-of-fangs":"Алтарь Клыков",
"venomous-abyss":"Отравленная бездна",
"tidebound-grotto":"Приливный грот",
"kings-rest":"Гробница королей",
"ruby-life-pools":"Рубиновые Омуты Жизни",
"temple-of-sethraliss":"Храм Сетралисс",
};
const bosses = [
  [2888,"Нек'зали Душительница Душ","Nek'zali the Soulcoiler"],
  [2874,"Погребенные стражи","Entombed Sentinels"], [2894,"Потерявшиеся исследователи","The Lost Explorers"],
  [2882,"Вашник Тлетворный","Vashnik the Malignant"], [2871,"Ссзорак","Sszorak"], [2887,"Два Клыка","The Twin Fangs"],
  [2883,"Спиральный алтарь","The Coiled Altar"], [2895,"Ула'тек","Ula'tek"],
] as const;
function toggle<T>(values: T[] = [], id: T) {
  return values.includes(id) ? values.filter(v=>v!==id) : [...values,id];
}
export function FarmFilters({settings, change, ru, disabled}: {
  settings: GearFarmSettings; change: (next: GearFarmSettings) => void; ru: boolean; disabled:boolean;
}) {
  const sources = requestedFarmRules({...settings,excludedSources:undefined});
  const enabled = sources.filter(r=>!settings.excludedSources?.includes(r.slug));
  const raid = enabled.some(r=>r.slug==="venomous-abyss");
  const count = (settings.excludedItems?.length ?? 0)+(settings.excludedBosses?.length ?? 0);
  return <details className={styles.moreTargets} data-farm-filters>
    <summary>{ru ? "Локации и боссы" : "Locations and bosses"} · {enabled.length}/{sources.length}
      {settings.thisWeek && raid ? ru ? " · На этой неделе" : " · This week" : ""}
      {count ? (ru ? " · Исключено " : " · Excluded ")+count : ""}</summary>
    <fieldset className={styles.choices} disabled={disabled}>
      <div className={styles.filters}>
        <button type="button" className={styles.filter} onClick={()=>change({...settings,excludedSources:undefined,excludedBosses:undefined,excludedItems:undefined})}>{ru?"Вернуть всё":"Restore all"}</button>
        {sources.some(s=>s.group==="dungeon") && <button type="button" className={styles.filter} onClick={()=>change({...settings,excludedSources:sources.filter(s=>s.group!=="dungeon").map(s=>s.slug)})}>{ru?"Только подземелья":"Dungeons only"}</button>}
        <button type="button" className={styles.filter} onClick={()=>change({...settings,excludedSources:sources.filter(s=>s.slug!=="venomous-abyss").map(s=>s.slug)})}>{ru?"Только рейд":"Raid only"}</button>
      </div>
      <div className={styles.locations}>{sources.map(r=><label key={r.slug} className={styles.enhance}>
        <input type="checkbox" checked={!settings.excludedSources?.includes(r.slug)}
          onChange={()=>change({...settings,excludedSources:toggle(settings.excludedSources,r.slug)})}/>
        {ru ? names[r.slug] ?? r.name : r.name}</label>)}</div>
      {raid && !settings.vault && <label className={styles.enhance}><input type="checkbox" checked={!!settings.thisWeek}
        onChange={event=>change({...settings,thisWeek:event.target.checked})}/>{ru?"Пропустить убитых за неделю на этой сложности":"Skip bosses killed this week on this difficulty"}</label>}
      {raid && <details><summary>{ru?"Боссы рейда":"Raid bosses"} · {bosses.filter(([id])=>!settings.excludedBosses?.includes(id)).length}/{bosses.length}</summary>
        <div className={styles.locations}>{bosses.map(([id,russian,english])=><label key={id} className={styles.enhance}>
          <input type="checkbox" checked={!settings.excludedBosses?.includes(id)} onChange={()=>change({...settings,excludedBosses:toggle(settings.excludedBosses,id)})}/>
          {ru?russian:english}</label>)}</div></details>}
      {!!settings.excludedItems?.length && <button type="button" className={tools.quiet} onClick={()=>change({...settings,excludedItems:undefined})}>
        {ru?"Вернуть исключённые предметы":"Restore excluded items"} ({settings.excludedItems.length})</button>}
    </fieldset>
  </details>;
}
