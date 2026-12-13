// Plain IDs retain their existing progress. Reserve a disjoint range above
// signed 32-bit IDs for (base, suffix) pairs in the Forever journal only.
const offset=2**31, radix=2**16;

export function foreverProgressId(item?:{id?:number;randomSuffix?:number}) {
  if(!item?.id||!Number.isSafeInteger(item.id)||item.id<1||item.id>=offset)return;
  const suffix=item.randomSuffix;
  if(suffix===undefined||suffix===0)return item.id;
  if(!Number.isSafeInteger(suffix)||suffix<1||suffix>=radix)return;
  return offset+item.id*radix+suffix;
}

export function isForeverRollId(id:number) {
  const packed=id-offset;
  return Number.isSafeInteger(id)&&packed>=radix&&packed<offset*radix&&packed%radix!==0;
}
