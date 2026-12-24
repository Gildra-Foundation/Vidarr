import "server-only";
import { createHash, createCipheriv, createDecipheriv, randomBytes } from "node:crypto";
import { closeSync,openSync,unlinkSync,statSync,mkdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { readdir, stat, unlink } from "node:fs/promises";
import { join } from "node:path";
import { gzipSync, gunzipSync } from "node:zlib";

export const archiveLifetime = 7 * 86400000;
let nextSweep = 0;
async function trim(dir: string) {
  const files: {path:string; time:number; size:number}[] = [];
  for (const name of await readdir(dir)) {
    if (!/^[a-f0-9]{64}(\.tmp-[a-f0-9]+)?$/.test(name)) continue;
    const path = join(dir,name);
    const info = await stat(path).catch(() => undefined);
    if (info) files.push({path, time:info.mtimeMs, size:info.size});
  }
  let bytes = 0;
  for (const entry of files.sort((a,b) => b.time - a.time)) {
    bytes += entry.size;
    if (entry.time + archiveLifetime < Date.now() || bytes > 128*1024*1024) await unlink(entry.path).catch(() => {});
  }
}
// The session signing secret never leaves this process. Authenticate each
// file against its owner and scope. No token, profile or task is serialized.
export function farmArchive(identity: string, namespace: "gear-farm-v3" | "combat-profiles-v1" = "gear-farm-v3") {
  const root = process.env.GILDRA_AUCTION_STATE_DIR, secret = process.env.AUTH_SECRET;
  if (!root || !secret) return;
  const dir = join(root,namespace);
  const key = createHash("sha256").update(JSON.stringify([namespace,secret,identity])).digest();
  const path = join(dir,createHash("sha256").update(key).digest("hex"));
  return {
    exclusive<T>(work:()=>T) {
      mkdirSync(dir,{recursive:true,mode:0o700});
      const lock=path+".lock";
      try {
        if (Date.now()-statSync(lock).mtimeMs>60000) unlinkSync(lock);
      } catch { /* No abandoned writer. */ }
      const fd=openSync(lock,"wx",0o600);
      try { return work(); }
      finally { closeSync(fd); unlinkSync(lock); }
    },
    read() {
      try {
        const bytes = readFileSync(path);
        const cipher = createDecipheriv("aes-256-gcm",key,bytes.subarray(0,12));
        cipher.setAuthTag(bytes.subarray(12,28));
        const payload = Buffer.concat([cipher.update(bytes.subarray(28)),cipher.final()]);
        return JSON.parse(gunzipSync(payload,{maxOutputLength: 8*1024*1024}).toString());
      } catch (error) {
        // A missing archive is a first visit. A failed read of persistent profiles
        // must block writes, otherwise saving one character can erase every other one.
        if (namespace === "combat-profiles-v1" && (error as NodeJS.ErrnoException)?.code !== "ENOENT")
          throw new Error("storage_unavailable");
        return undefined;
      }
    },
    save(value: unknown) {
      try {
        const raw = Buffer.from(JSON.stringify(value));
        if (raw.length > 8*1024*1024) return false;
        const iv = randomBytes(12), cipher = createCipheriv("aes-256-gcm",key,iv);
        const encrypted = Buffer.concat([cipher.update(gzipSync(raw,{level:1})),cipher.final()]);
        mkdirSync(dir,{recursive:true,mode:0o700});
        const tmp = path + ".tmp-" + iv.toString("hex");
        writeFileSync(tmp,Buffer.concat([iv,cipher.getAuthTag(),encrypted]),{mode:0o600,flag:"wx"});
        renameSync(tmp,path);
        if (namespace === "gear-farm-v3" && Date.now() >= nextSweep) {
          nextSweep = Date.now() + 600000;
          void trim(dir).catch(() => {});
        }
        return true;
      } catch { return false; }
    },
  };
}
