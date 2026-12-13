// Only public catalog data belongs here. Each consumer gets a detached copy.
// A cancelled request must not abort a read shared with another player.
export function sourcePool<T>(load:(key:string,signal:AbortSignal)=>Promise<T>,
  reusable:(value:T)=>boolean, concurrency=3, lifetime=120_000) {
  const values=new Map<string,{until:number;value:T}>();
  const pending=new Map<string,Promise<T>>();
  const waiting:Array<()=>void>=[];
  let active=0;
  async function start(key:string) {
    if(active>=concurrency)await new Promise<void>(resolve=>waiting.push(resolve));
    else active++;
    try {
      const value=await load(key,AbortSignal.timeout(30_000));
      if(reusable(value)){
        values.set(key,{value,until:Date.now()+lifetime});
        if(values.size>32)values.delete(values.keys().next().value!);
      }
      return value;
    }finally{
      pending.delete(key);
      const next=waiting.shift();
      if(next)next();else active--;
    }
  }
  return async (key:string,signal:AbortSignal)=>{
    signal.throwIfAborted();
    const cached=values.get(key);
    if(cached&&cached.until>Date.now())return structuredClone(cached.value);
    const task=pending.get(key)??start(key);
    pending.set(key,task);
    const value=await task;
    signal.throwIfAborted();
    return structuredClone(value);
  };
}
