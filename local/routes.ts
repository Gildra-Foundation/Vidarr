import * as r0 from "@/app/api/wow/auction-gear-plans/route";
import * as r1 from "@/app/api/wow/auction-shopping-list/route";
import * as r2 from "@/app/api/wow/gear-farm-plans/route";
import * as r3 from "@/app/api/wow/gear-profiles/route";
import * as r4 from "@/app/api/wow/gear-replay/route";
import * as r5 from "@/app/api/wow/gear-progress/route";
import * as r6 from "@/app/api/wow/gear-inventory/route";
import * as r7 from "@/app/api/wow/forever/auction/route";
import * as r8 from "@/app/api/wow/gear-simulation/route";
import * as r9 from "@/app/api/wow/gear-candidates/route";
export const routes = new Map([
  ["/api/wow/auction-gear-plans",r0],
  ["/api/wow/auction-shopping-list",r1],
  ["/api/wow/gear-farm-plans",r2],
  ["/api/wow/gear-profiles",r3],
  ["/api/wow/gear-replay",r4],
  ["/api/wow/gear-progress",r5],
  ["/api/wow/gear-inventory",r6],
  ["/api/wow/forever/auction",r7],
  ["/api/wow/gear-simulation",r8],
  ["/api/wow/gear-candidates",r9],
]);
export {exportCharacter,importCharacter,initial,marketSize,equipmentFor,auctionApplicationToken} from "./inputs";
