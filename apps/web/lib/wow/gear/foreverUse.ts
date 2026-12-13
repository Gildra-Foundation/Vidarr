// One use, before mitigation. Never infer a pet attack rate from a spell cast
// time. Counts are landed hits or completed ticks, not predicted events.
// Spell records 9515, 11828/11841, 17447 and 6251/17501 in verify_use_values.py.
const effects = {
  3456: {initial:180, max:86400},
  9492: {initial:1, max:1000},
  11808: {initial:10, max:10},
  13382: {initial:1, max:1000},
};
export type UseId = keyof typeof effects;
export function isUseItem(id?:number):id is UseId {
  return typeof id==="number"&&Object.hasOwn(effects,id);
}
export function activationParameters(id:UseId) {
  return effects[id];
}
export function activation(id:UseId,raw:string) {
  const count=Number(raw);
  if(!/^\d+$/.test(raw)||!Number.isSafeInteger(count)||count>effects[id].max)return;
  switch(id){
    case 3456:return {kind:"hound",seconds:Math.min(count,180)} as const;
    case 9492:return {kind:"lightning",min:189*count,max:209*count,shield:5} as const;
    case 11808:return {kind:"transfer",min:59*count,max:99*count} as const;
    case 13382:return {kind:"cannon",min:85*count,max:139*count,undeadMin:170*count,undeadMax:278*count} as const;
  }
}
