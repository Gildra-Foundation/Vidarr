type Outcome={mode?:string;domainSize?:string;source?:string;scored?:number;domainExhausted?:boolean;budgetCopper?:number};
export function foreverEmpty(job:Outcome,lang:"en"|"ru") {
  const ru=lang==="ru";
  if (job.domainSize==="1") {
    if(job.source==="loot") return ru?"В выбранных местах нет подходящей замены для этих слотов. Выберите другие места или слоты.":
      "No eligible replacements in these locations. Try other locations or slots.";
    if(job.budgetCopper===0) return ru?"Бюджет равен нулю. Бесплатных замен для этих слотов нет.":
      "The budget is zero and there are no free replacements for these slots.";
    return ru?"Нет подходящих замен в рамках бюджета. Измените бюджет или слоты.":
      "No eligible replacements within budget. Change your budget or slots.";
  }
  if(job.mode==="quick"&&!job.domainExhausted) return ru?"Быстрый поиск не подтвердил прирост DPS. Для полной проверки сузьте выбор слотов и запустите полный поиск.":
    "Quick search found no confirmed DPS gain. Narrow your slot selection and run a full search.";
  if((job.scored??0)<=1) return ru?"С учётом ограничений экипировки и бюджета доступна только текущая сборка.":
    "Only your current loadout fits the equipment and budget constraints.";
  return ru?"Ни одна проверенная замена не повысила DPS с учётом погрешности расчёта.":
    "No tested replacement increased DPS beyond the simulation margin of error.";
}
