import {parseSlots, retailSlots} from "./gear/slots";

export const auctionGearSlots = retailSlots;
export type AuctionGearSlot = typeof auctionGearSlots[number];
export function parseAuctionGearSlots(value: unknown): AuctionGearSlot[] {
  return parseSlots("retail",value);
}
