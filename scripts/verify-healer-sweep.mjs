// Test the entire accepted haste interval at increments of 0.01.
import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { healingTrial } from "../apps/web/lib/wow/gearFarm/healing.ts";

const directory = process.argv[2];
const profiles = JSON.parse(readFileSync(join(directory, "healer-profiles.json")));
const rows = [];
for (const { spec, stats } of profiles) {
  for (let k = 50; k <= 500; k++) {
    for (const party of [false, true]) {
      const factors = {
        power: stats.spell_power,
        crit: stats.spell_crit.value / 100,
        vers: stats.versatility_healing_done_bonus / 100,
        haste: k / 100,
      };
      rows.push({ spec, k, party, factors, trial: healingTrial(spec, factors, party) });
    }
  }
}
writeFileSync(join(directory, "healer-sweep.json"), JSON.stringify(rows) + "\n");
console.log(rows.length, "healing trials");
