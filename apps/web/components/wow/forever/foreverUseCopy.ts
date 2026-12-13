import type {activation} from "@/lib/wow/gear/foreverUse";

type Result=ReturnType<typeof activation>;
export const foreverUseCopy={
  en:{
    equipped:"Equipped item · per use",next:"New item · per use",
    label:{3456:"Seconds left in combat",9492:"Targets hit",11808:"Completed channel seconds",13382:"Hits in 10 seconds"},
    describe(r:Result,max:number){
      if(!r)return `Enter a whole number from 0 to ${max}.`;
      if(r.kind==="hound")return `The hound can be active for up to ${r.seconds}s. Damage is unknown.`;
      const range=`${r.min}–${r.max}`;
      if(r.kind==="transfer")return `Mana users exchange ${range} health for ${range} mana, up to their mana cap.`;
      if(r.kind==="lightning")return `Lightning deals ${range} Nature damage. The shield deals ${r.shield} per trigger.`;
      return `Holy damage — ${range}, or ${r.undeadMin}–${r.undeadMax} against undead.`;
    },
  },
  ru:{
    equipped:"Надетая вещь · за одно использование",next:"Новая вещь · за одно использование",
    label:{3456:"До конца боя, сек.",9492:"Целей поражено",11808:"Полных секунд канала",13382:"Попаданий за 10 сек."},
    describe(r:Result,max:number){
      if(!r)return `Введите целое число от 0 до ${max}.`;
      if(r.kind==="hound")return `Гончая может быть в бою до ${r.seconds} сек. Урон неизвестен.`;
      const range=`${r.min}–${r.max}`;
      if(r.kind==="transfer")return `Для классов с маной — ${range} здоровья в обмен на ${range} маны до её максимума.`;
      if(r.kind==="lightning")return `Молния — ${range} урона от сил природы. Щит — ещё ${r.shield} за срабатывание.`;
      return `Урон от светлой магии — ${range}, по нежити — ${r.undeadMin}–${r.undeadMax}.`;
    },
  },
};
