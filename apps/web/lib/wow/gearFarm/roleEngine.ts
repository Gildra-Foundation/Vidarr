// A role character, its gear variants and both tank encounters use one DBC.
export const roleBuild="12.1.7.71401";
export const roleEngine="SimulationCraft 1210-01 · 8845492";
export const roleBuildHeader="X-Gildra-Farm-Build";

export function roleBuildFor(role:string,build?:string) {
  if(role!=="tank"&&role!=="healer")return;
  if(build!==undefined&&build!==roleBuild)throw new Error("farm_rules_update_required");
  return roleBuild;
}
