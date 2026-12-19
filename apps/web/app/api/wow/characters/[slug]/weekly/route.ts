import { auth } from "@/auth";
import { getBattleNetCharacterBySlug } from "@/lib/wow/battleNetCharacters";
import { readRaidWeek } from "@/lib/wow/gearFarm/weekly";

const modes = ["raid-finder","normal","heroic","mythic"] as const;
function reply(body:unknown,status=200) {
  return Response.json(body,{status,headers:{"Cache-Control":"private, no-store"}});
}

export async function GET(request:Request,{params}:{params:Promise<{slug:string}>}) {
  const token = (await auth())?.battleNetAccessToken;
  if (!token) return reply({error:"session_expired"},401);
  const difficulty = new URL(request.url).searchParams.get("difficulty");
  const mode = modes.find(m=>m===difficulty);
  if (!mode) return reply({error:"invalid_difficulty"},400);
  try {
    const hero = await getBattleNetCharacterBySlug(token,"en",(await params).slug,request.signal);
    if (!hero) return reply({error:"character_not_found"},404);
    const week = await readRaidWeek(hero,mode,token,request.signal);
    if (week.resetAt) return reply({count:new Set(week.killed).size,reset:Date.parse(week.resetAt)});
  } catch { /* Missing permissions and incomplete periods must never look like zero kills. */ }
  return reply({error:"unavailable"},503);
}
