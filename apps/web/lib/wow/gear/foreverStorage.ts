// Preview only. The worker checks all 17 equipped instances and each physical position.
export function foreverStorage(text:string){
  if(!text.trimStart().startsWith("{"))return;
  try{
    const data=JSON.parse(text);
    if(data?.format==="wowarcana-bank-v1"&&data.edition==="forever"&&data.level===60&&
      typeof data.name==="string"&&data.name.trim()&&typeof data.realm==="string"&&data.realm.trim()&&
      Array.isArray(data.equipped)&&data.equipped.length===17&&Array.isArray(data.bags)&&Array.isArray(data.bank)&&
      data.bags.length+data.bank.length<=512&&Object.keys(data).length===8){
      return {kind:"bank" as const,name:data.name as string,realm:data.realm as string,
        bags:Number(data.bags.length),bank:Number(data.bank.length),data};
    }
    if(Array.isArray(data?.items)&&data.items.length>0&&data.items.length<=512&&Object.keys(data).length===1){
      return {kind:"bags" as const,data};
    }
  }catch{
    // Allow partial pasted JSON to be corrected without losing the selection.
  }
  return {kind:"invalid" as const};
}
