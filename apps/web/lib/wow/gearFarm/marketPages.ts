// Store only a detached shortlist, never a token, price authorization,
// simulation output or account profile. Check live prices again at checkout.
export function marketPages<T>() {
  const pages=new Map<string,{until:number;page:T}>();
  return {
    read(key:string,now=Date.now()) {
      const row=pages.get(key);
      if(!row || row.until<=now) {pages.delete(key);return;}
      return structuredClone(row.page);
    },
    save(key:string,page:T,now=Date.now()) {
      pages.delete(key);
      pages.set(key,{until:now+120_000,page:structuredClone(page)});
      if(pages.size>8) pages.delete(pages.keys().next().value!);
    },
  };
}
