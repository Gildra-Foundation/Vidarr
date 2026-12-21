import {foreverControls} from "@/lib/wow/gear/foreverControls";
import { abilityIcon, foreverFuryIcons } from "@/lib/games/wow/assets";
import { resolveRotationAbilitySpellId } from "@/lib/platform/rotation/spellIds";
import { retailControls, policyAbilities, type CombatCondition, type CombatAbility, type Edition } from "@/lib/wow/gear/combatPolicy";

type Pair = [string,string];
const buttons:Record<string,[string,string,string,string]> = {
  bloodrage:["Bloodrage","Кровавая ярость","Spend health to gain rage immediately and over time.","Тратит здоровье и восполняет ярость сразу и постепенно."],
  "death-wish":["Death Wish","Жажда смерти","An offensive cooldown that increases physical damage.","Временно увеличивает физический урон."],
  whirlwind:["Whirlwind","Вихрь","Strike nearby enemies with a spinning attack.","Круговой удар по ближайшим противникам."],
  execute:["Execute","Казнь","Spend rage to finish a vulnerable target.","Расходует ярость для добивания уязвимой цели."],
  cleave:["Cleave","Рассекающий удар","Queue a swing that hits an additional enemy.","Следующий удар задевает ещё одного противника."],
  "heroic-strike":["Heroic Strike","Удар героя","Spend rage to empower the next weapon swing.","Расходует ярость для усиления следующей автоатаки."],
  "sunder-armor":["Sunder Armor","Раскол брони","Reduce the target’s armor. Stacks up to five times.","Снижает броню цели. Суммируется до пяти раз."],
  bloodthirst:["Bloodthirst","Кровожадность","A melee attack that also provides healing.","Атака ближнего боя с восстановлением здоровья."],
  "raging-blow":["Raging Blow","Яростный выпад","Strike with both weapons to generate rage.","Удар обоими оружиями восполняет ярость."],
  rampage:["Rampage","Буйство","Spend rage on a series of attacks that trigger Enrage.","Серия ударов расходует ярость и вызывает исступление."],
  avatar:["Avatar","Аватара","Transform to increase your damage for a short time.","Временно меняет облик и повышает урон."],
  recklessness:["Recklessness","Безрассудство","Temporarily increase rage generation and critical strike chance.","Временно повышает накопление ярости и вероятность критического удара."],
};
const foreverSpells:Record<string,number>={bloodrage:2687,"death-wish":12328,whirlwind:1680,execute:20662,
  cleave:20569,"heroic-strike":11567,"sunder-armor":11597,bloodthirst:23894};
export function abilities(edition:Edition,spec?:string):CombatAbility[]{
  if(edition==="retail"&&spec&&Object.hasOwn(retailControls,spec))
    return retailControls[spec].map(({key,spell,en,ru,icon})=>({key,spell,name:{en,ru},icon:"/assets/wow/ui/rotation/"+icon+".webp"}));
  if(edition==="forever"&&spec&&Object.hasOwn(foreverControls,spec))
    return Object.entries(foreverControls[spec].actions).map(([key,[spell,en,ru,,,icon]])=>({key,spell,icon,name:{en,ru}}));
  return policyAbilities[edition].map(key=>({
    key, name:{en:buttons[key][0],ru:buttons[key][1]},
    icon:edition==="forever"?foreverFuryIcons[key]:abilityIcon(key)!,
    spell:edition==="forever"?foreverSpells[key]:resolveRotationAbilitySpellId(key)!,
    ...(key==="death-wish"?{talent:{tree:1,index:12}}:{}),
  }));
}
export function hint(key:string,ru:boolean,spec?:string){
  if(spec&&Object.hasOwn(retailControls,spec)){
    const index=retailControls[spec].findIndex(b=>b.key===key);
    const name=retailControls[spec][index][ru?"ru":"en"];
    const group=(...keys:string[])=>keys.includes(key);
    const hint=group("dispatch","envenom","eviscerate","ferocious-bite")?["Spend combo points. In ability set mode, wait for five.","Приём завершения серии. В режиме набора ждёт пять приёмов."]:
      group("moonfire","agony","shadow-word-pain","flame-shock")?["Refresh periodic damage when it is about to expire.","Обновляет периодический урон перед окончанием эффекта."]:
      group("arcane-barrage")?["In ability set mode, wait for four Arcane Charges if Arcane Blast or Arcane Orb is selected.","В режиме набора ждёт четыре заряда, если выбрана «Чародейская вспышка» или «Чародейский шар»."]:
      group("pyroblast","ice-lance")?["Uses a proc when the basic cast is also selected in ability set mode.","В режиме набора вместе с базовой атакой ждёт срабатывания эффекта."]:
      ["Ability set priority "+(index+1)+". Requires available resources and cooldown.","Приоритет в наборе "+(index+1)+". Нужны ресурс и готовность способности."];
    return name+" · "+hint[ru?1:0];
  }
  if(spec&&Object.hasOwn(foreverControls,spec))return foreverControls[spec].actions[key][ru?4:3];
  const text=buttons[key][ru?3:2];
  if(spec==="fury-warrior" && (key==="bloodthirst" || key==="raging-blow")){
    return text+(ru?" Во время «Безрассудства» усиленная талантом версия сохраняет приоритет и условия этой кнопки.":" During Recklessness, the talent replacement uses this button’s priority and conditions.");
  }
  return text;
}
const labels:Record<string,Pair>={
  rage:["Rage","Ярость"],targets:["Targets","Целей"],seconds:["Elapsed, s","Прошло, с"],
  remaining:["Remaining, s","Осталось, с"],stacks:["Flurry stacks","Заряды «Шквала»"],
  health:["Target HP, %","Здоровье цели, %"],phase:["Phase","Фаза"],buff:["Buff","Эффект"],
  "death-wish":["Death Wish","Жажда смерти"],flurry:["Flurry","Шквал"],enrage:["Enrage","Исступление"],
  recklessness:["Recklessness","Безрассудство"],avatar:["Avatar","Аватара"],
  leaderOfThePack:["Leader of the Pack","Вожак стаи"],trueshotAura:["Trueshot Aura","Аура меткого выстрела"],
  markOfTheWild:["Mark of the Wild","Знак дикой природы"],windfuryTotem:["Windfury Totem","Тотем неистовства ветра"],
  raid:["Raid buffs","Рейдовые усиления"],
};
export function label(key:string,ru:boolean){return labels[key][ru?1:0];}

export const editorCopy={
  en:{short:"30 s",minutes:" min",loadError:"Could not load profiles"},
  ru:{short:"30 с",minutes:" мин",loadError:"Не удалось загрузить профили"},
};

export function conditionSummary(conditions: CombatCondition[],ru:boolean) {
  const t=(en:string,r:string)=>ru?r:en;
  return conditions.map(c=>
        c.kind==="buff"?label(c.aura,ru)+(c.active?t(" active"," есть"):t(" absent"," нет")):
        c.kind==="phase"?(c.value==="execute"?t("Execute","Казнь"):t("Before Execute","До казни")):
        label(c.kind,ru)+(c.op==="gte"?" ≥ ":" ≤ ")+c.value).join(t(" and "," и "));
}
