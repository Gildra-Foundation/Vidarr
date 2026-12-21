import {auth} from "@/auth";
import {gearOwner} from "@/lib/wow/gear/owner";
import {combatStore} from "@/lib/wow/gear/combatStore";

const reply=(body:unknown,status=200)=>Response.json(body,{status,headers:{"Cache-Control":"private, no-store"}});
export async function POST(request:Request) {
  const origin=request.headers.get("origin");
  if(request.headers.get("sec-fetch-site")==="cross-site"||
    (origin&&(!URL.canParse(origin)||new URL(origin).host!==(request.headers.get("x-forwarded-host")??request.headers.get("host")))))return reply({},403);
  const owner=gearOwner(await auth());
  if(!owner)return reply({},401);
  if(!request.headers.get("content-type")?.startsWith("application/json") || !request.body)return reply({},400);
  const reader=request.body.getReader();
  const parts:Uint8Array[]=[];
  let bytes=0;
  try {
    for(;;){
      const {done,value}=await reader.read();
      if(done)break;
      bytes+=value.byteLength;
      if(bytes>16384){await reader.cancel();return reply({},413);}
      parts.push(value);
    }
    const input=JSON.parse(Buffer.concat(parts).toString("utf8"))??{};
    const store=combatStore(owner,input.edition,input.character,input.spec);
    if(input.action==="list")return reply(store.read());
    const result=store.change(input);
    return reply(result,"conflict" in result?409:200);
  } catch(error) {
    return reply({},error instanceof SyntaxError || error instanceof Error && error.message.startsWith("invalid_")?400:503);
  }
}
