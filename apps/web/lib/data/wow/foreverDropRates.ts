import "server-only";
import observations from "@/data/wow/forever/observed-rates.json";
import counts from "@/data/wow/forever/item-counts.json";
import wowhead from "@/data/wow/forever/wowhead-rates.json";
import raidRates from "@/data/wow/forever/raid-rates.json";
import {selectedRates,withRaidRates,withItemCounts,withWowheadRates} from "@/lib/wow/gear/dropFrequency";

const book=withRaidRates(withWowheadRates(withItemCounts(observations,counts),wowhead),raidRates);
export const foreverDropRates=(...args:Parameters<typeof selectedRates>[1][])=>selectedRates(book,args.flat());
