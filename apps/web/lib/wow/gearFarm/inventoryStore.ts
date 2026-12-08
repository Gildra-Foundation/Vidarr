import "server-only";
import {importedResources} from "./resources";
import {exportMinute} from "./vaultExport";
import {randomUUID} from "node:crypto";
import {farmArchive} from "./archive";
import {parseSimcExport,type InventoryExport} from "../gear/simcImport";

export function inventoryStore(owner:string,slug:string) {
  const store=farmArchive(JSON.stringify(["retail","simc",owner,slug]));
  return {
    save(text:string,timeZone?:string){
      const inventory=parseSimcExport(text,"retail");
      inventory.importedAt=Date.now();
      if(inventory.vault.length){
        const exportedAt=exportMinute(text,inventory,timeZone);
        if(exportedAt!==undefined)inventory.exportedAt=exportedAt;
      }
      const importId=randomUUID();
      if(!store?.save({inventory,importId,expires:Date.now()+86400000}))throw new Error("storage_unavailable");
      return {importId,resources:importedResources(inventory.currencies),bags:inventory.bags.length,vault:inventory.vault.length,skipped:inventory.skipped,marks:Object.keys(inventory.marks).length};
    },
    read(id:string):InventoryExport {
      const row=store?.read();
      if(!row||row.importId!==id||row.expires<=Date.now())throw new Error("inventory_expired");
      return row.inventory;
    },
    clear(){if(!store?.save(null))throw new Error("storage_unavailable");},
  };
}
