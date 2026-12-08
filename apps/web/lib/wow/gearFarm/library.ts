import {retailSnapshot,type Snapshot} from "../gear/comparison";
import "server-only";
import { randomUUID } from "node:crypto";
import { archiveLifetime, farmArchive } from "./archive";
import { parseFarmJob, sameFarmScope, type GearFarmScope, type RecoverableGearFarmJob } from "./recovery";

export type SavedFarm = {
  id: string;
  label: string;
  snapshot?: Snapshot;
  scope: GearFarmScope;
  jobId: string;
  choice?: "cheap" | "fast" | "dps";
};
type Entry = SavedFarm & { job: RecoverableGearFarmJob };

export function farmLibrary(owner: string, scope: GearFarmScope) {
  const archive = farmArchive(JSON.stringify(["library", owner, scope.characterSlug, scope.profileKey, scope.locale]));
  function read(): Entry[] {
    const data = archive?.read();
    return Array.isArray(data) ? data.filter(row => row.job.expiresAt > Date.now()) : [];
  }
  function persist(rows: Entry[]) {
    if (!archive?.save(rows)) throw new Error("library_unavailable");
  }
  return {
    list: () => read().map(({ id, label, scope, jobId, choice,job }) => ({ id, label, scope, jobId, choice,snapshot:retailSnapshot(job.result,choice) })),
    get(id: string) {
      return read().find(row => row.id === id && sameFarmScope(row.scope, scope))?.job;
    },
    save(value: unknown, name: unknown, choice: unknown) {
      const job = parseFarmJob(value, scope);
      if (job.status !== "completed" || job.expiresAt <= Date.now() ||
        typeof name !== "string" || !name.trim() || name.length > 48 ||
        (choice !== undefined && (choice !== "cheap" && choice !== "fast" && choice !== "dps" || !job.result?.alternatives)))
        throw new Error("invalid_plan_request");
      const rows = read();
      if (rows.length >= 6) throw new Error("library_full");
      const entry: Entry = { id: randomUUID(), label: name.trim(), choice, scope, jobId: job.id,
        job: { ...job, expiresAt: job.createdAt + archiveLifetime } };
      persist([entry, ...rows]);
    },
    remove(id: string) {
      const rows = read();
      if (!rows.some(row => row.id === id)) return false;
      persist(rows.filter(row => row.id !== id));
      return true;
    }
  };
}
