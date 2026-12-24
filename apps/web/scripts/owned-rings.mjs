import assert from 'node:assert/strict';
import {applyOwnedAuctionGearChanges,customizedAuctionGearOptions} from '../lib/wow/auctionGearEnhancedConfiguration.ts';
import {prepareGearLoadout} from '../lib/wow/gearSimulation.ts';

// Reconstruct SimC input from the actual instance edits seen by the worker.
// Match on slot, item, bonuses and installed effects, never DPS or receipt cost.
export function ownedRings(data) {
  const equipment={equipped_items:Object.entries(data.loadout).map(([slotType,item])=>{
    const params=new URLSearchParams(item.encoded_item.replaceAll(',','&'));
    const gem=Number(params.get('gem_id')), enchant=Number(params.get('enchant_id'));
    assert.deepEqual(item.socket_colors,[7,0,0]);
    return {slot:{type:slotType},item:{id:item.id},level:{value:item.ilevel},item_class:{id:4},item_subclass:{id:0},
      inventory_type:{type:'FINGER'},spells:[],bonus_list:params.get('bonus_id').split('/').map(Number),
      sockets:[{socket_type:{type:'PRISMATIC'},...(gem?{item:{id:gem}}:{})}],
      enchantments:enchant?[{enchantment_slot:{id:0},enchantment_id:enchant}]:[]};
  })};
  function locate(picks,owned,loadout){
    const plan=prepareGearLoadout({selections:picks,equipment,loadout,specId:data.spec});
    const patched=applyOwnedAuctionGearChanges(plan.equipment,owned??[]);
    const gear={};
    for(const [j,slot] of data.selectedSlots.entries()){
      const pick=picks.find(o=>o.candidate.slotType===slot);
      const item=pick?data.catalog[pick.candidate.itemId]:data.loadout[slot];
      const retained=patched.equipped_items.find(r=>r.slot.type===slot);
      const gem=pick?pick.customization?.gemIds?.[0]:retained.sockets[0].item?.id;
      const enchant=pick?pick.customization?.enchantId:retained.enchantments[0]?.enchantment_id;
      const bonus=pick?pick.candidate.variants[0].bonusIds:retained.bonus_list;
      gear['finger'+(j+1)]=item.name+',id='+item.id+',bonus_id='+bonus.join('/')+
        (gem?',gem_id='+gem:'')+(enchant?',enchant_id='+enchant:'');
    }
    const i=data.rows.findIndex(row=>Object.keys(gear).every(k=>gear[k]===row.gear[k]));
    assert.notEqual(i,-1,JSON.stringify(gear));
    return i;
  }
  function index(row,options,loadout){
    const picks=customizedAuctionGearOptions(options.filter(o=>row.optionIds.includes(o.id)),row.configuration);
    const i=locate(picks,row.configuration.ownedChanges,loadout);
    assert.deepEqual(Object.fromEntries(row.configuration.consumables.map(c=>[c.itemId,c.quantity])),data.rows[i].quantities);
    return i;
  }
  return {equipment,locate,index};
}
