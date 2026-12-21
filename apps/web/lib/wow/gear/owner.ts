import "server-only";
import {createHash} from "node:crypto";

export function gearOwner(session?:{farmAccount?:string;battleNetAccessToken?:string}|null) {
  if (!session?.battleNetAccessToken)return;
  const key=session.farmAccount ? `bnet-account:${process.env.BATTLENET_REGION??"eu"}:${session.farmAccount}` : `battle-net:${session.battleNetAccessToken}`;
  return createHash("sha256").update(key).digest("hex");
}

export function foreverOwner(account:string|undefined,cookie:string) {
  return createHash("sha256").update(account?"forever:account:"+account:"forever:guest:"+cookie).digest("hex");
}
