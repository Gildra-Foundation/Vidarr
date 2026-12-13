// Only a refusal from the queue guarantees there is no accepted job.
// A lost response, duplicate owner or rate limit must not replay a POST.
export class QueueFull extends Error {}

export async function admit<T>(submit:()=>Promise<T>, wait:(ms:number)=>Promise<boolean>) {
  for (let attempt=1; ; attempt++) {
    try {
      return await submit();
    } catch (error) {
      if (!(error instanceof QueueFull) || attempt > 120) throw error;
      if (!await wait(Math.min(15,5*attempt)*1000 + Math.floor(Math.random()*1500))) return;
    }
  }
}
