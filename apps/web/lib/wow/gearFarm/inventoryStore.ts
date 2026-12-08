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
      const quotes=[...inventory.worn??[],...inventory.bags].filter(r=>r.npc);
      let expires=inventory.importedAt+86400000;
      if(inventory.vault.length||quotes.length){
        const exportedAt=exportMinute(text,inventory,timeZone);
        if(exportedAt!==undefined)inventory.exportedAt=exportedAt;
        if(quotes.length){
          if(exportedAt===undefined||exportedAt>inventory.importedAt||exportedAt+86400000<=inventory.importedAt)
            throw new Error("invalid_export");
          expires=exportedAt+86400000;
        }
      }
      const importId=randomUUID();
      if(!store?.save({inventory,importId,expires}))throw new Error("storage_unavailable");
      return {importId,...(quotes.length?{npcPrices:quotes.filter(r=>r.npc?.length).length}:{}),resources:importedResources(inventory.currencies),bags:inventory.bags.length,vault:inventory.vault.length,skipped:inventory.skipped,marks:Object.keys(inventory.marks).length};
    },
    read(id:string):InventoryExport {
      const row=store?.read();
      if(!row||row.importId!==id||row.expires<=Date.now())throw new Error("inventory_expired");
      return row.inventory;
    },
    clear(){if(!store?.save(null))throw new Error("storage_unavailable");},
  };
}
