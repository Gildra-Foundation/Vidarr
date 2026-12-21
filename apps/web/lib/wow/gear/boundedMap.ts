// Refill a free lane immediately while retaining input order for ties.
// On failure stop assigning work and drain operations already in flight.
export async function boundedMap<T,R>(rows:readonly T[], width:number, signal:AbortSignal|undefined,
  run:(row:T,index:number)=>Promise<R>):Promise<R[]>{
  if(!Number.isSafeInteger(width)||width<1)throw new RangeError("Invalid lane count");
  signal?.throwIfAborted();
  const output=new Array<R>(rows.length);
  let next=0;
  let failure:{error:unknown}|undefined;
  await Promise.all(Array.from({length:Math.min(rows.length,width)},async()=>{
    while(!failure&&next<rows.length){
      const index=next++;
      try{
        signal?.throwIfAborted();
        output[index]=await run(rows[index],index);
      }catch(error){failure??={error};}
    }
  }));
  if(failure)throw failure.error;
  signal?.throwIfAborted();
  return output;
}
