import {auth} from "@/auth";
import {gearOwner} from "@/lib/wow/gear/owner";
import {inventoryStore} from "@/lib/wow/gearFarm/inventoryStore";
const reply=(body:unknown,status=200)=>Response.json(body,{status,headers:{"Cache-Control":"private, no-store"}});
export async function POST(request:Request) {
  const origin=request.headers.get("origin");
  if(request.headers.get("sec-fetch-site")==="cross-site"||
    (origin&&(!URL.canParse(origin)||new URL(origin).host!==(request.headers.get("x-forwarded-host")??request.headers.get("host")))))return reply({},403);
  const owner=gearOwner(await auth());
  if(!owner)return reply({},401);
  const slug=new URL(request.url).searchParams.get("character");
  if(!slug||slug.length>180||!request.headers.get("content-type")?.startsWith("text/plain"))return reply({},400);
  const reader=request.body?.getReader();
  if(!reader)return reply({},400);
  const parts:Uint8Array[]=[];
  let bytes=0;
  try {
    for(;;) {
      const {done,value}=await reader.read();
      if(done)break;
      bytes+=value.byteLength;
      if(bytes>262144){await reader.cancel();return reply({},413);}
      parts.push(value);
    }
    const text=Buffer.concat(parts).toString("utf8"), store=inventoryStore(owner,slug);
    if(text==="clear"){store.clear();return reply({});}
    return reply(store.save(text,request.headers.get("X-Export-Timezone")??undefined));
  } catch {return reply({},400);}
}
