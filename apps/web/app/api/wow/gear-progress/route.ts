import {auth} from "@/auth";
import {gearOwner} from "@/lib/wow/gear/owner";
import {progressStore} from "@/lib/wow/gear/progress";

const reply=(body:unknown,status=200)=>Response.json(body,{status,headers:{"Cache-Control":"private, no-store"}});
export async function POST(request:Request) {
  const origin=request.headers.get("origin");
  if(request.headers.get("sec-fetch-site")==="cross-site"||
    (origin&&(!URL.canParse(origin)||new URL(origin).host!==(request.headers.get("x-forwarded-host")??request.headers.get("host")))))return reply({},403);
  const owner=gearOwner(await auth());
  if(!owner)return reply({},401);
  if(!request.headers.get("content-type")?.startsWith("application/json") ||
     Number(request.headers.get("content-length"))>8192)return reply({},400);
  const text=await request.text();
  if(text.length>8192)return reply({},413);
  try {
    const {edition,profile,id,obtained,version,visit}=JSON.parse(text)??{};
    const store=progressStore(owner,edition,profile);
    if(id===undefined&&visit===undefined)return reply(store.read());
    const result=store.change(id,obtained,version,visit);
    return reply(result,result.conflict?409:200);
  } catch(error) {
    return reply({},error instanceof SyntaxError || error instanceof Error && error.message.startsWith("invalid_")?400:503);
  }
}
