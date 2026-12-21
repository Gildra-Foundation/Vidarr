import {gearOwner} from "@/lib/wow/gear/owner";
import {auth} from "@/auth";
import {getBattleNetCharacterBySlug} from "@/lib/wow/battleNetCharacters";
import {getBattleNetSimulationSnapshot} from "@/lib/wow/battleNetCharacterDetails";
import {readReplays,replayRotations} from "@/lib/wow/gear/rotationReplay";

const pending=new Set<string>();
const reply=(data:unknown,status=200)=>Response.json(data,{status,headers:{"Cache-Control":"private, no-store"}});
export async function POST(request:Request){
  const origin=request.headers.get("origin");
  if(request.headers.get("sec-fetch-site")==="cross-site"||
    (origin&&(!URL.canParse(origin)||new URL(origin).host!==(request.headers.get("x-forwarded-host")??request.headers.get("host")))))
    return reply({error:"cross_site_blocked"},403);
  const session=await auth();
  const token=session?.battleNetAccessToken;
  if(!token)return reply({error:"session_expired"},401);
  const owner=gearOwner(session)!;
  // Auction searches and older farm receipts use the current token's scope.
  const tokenOwner=gearOwner({battleNetAccessToken:token});
  if(pending.has(owner))return reply({error:"busy"},429);
  pending.add(owner);
  try{
    const reader=request.body?.getReader();
    if(!reader)return reply({error:"invalid_pair"},400);
    let text="";
    for(;;){
      const {done,value}=await reader.read();
      if(done)break;
      if(text.length+value.length>512)return reply({error:"invalid_pair"},413);
      text+=Buffer.from(value).toString("ascii");
    }
    const pair=readReplays(owner,JSON.parse(text),tokenOwner);
    const character=await getBattleNetCharacterBySlug(token,"en",pair[0].characterSlug,request.signal,{cache:"no-store"});
    if(!character)return reply({error:"character_not_found"},404);
    const armory=await getBattleNetSimulationSnapshot(token,character,request.signal,{professions:pair[0].source==="auction"});
    return reply(await replayRotations(pair,armory,request.signal));
  }catch{
    return reply({error:"replay_unavailable"},409);
  }finally{pending.delete(owner);}
}
