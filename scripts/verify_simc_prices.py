"""Replay the released addon formatter and the Blizzard rank sum with controlled prices."""
import argparse
import ctypes as c
import hashlib
import json
from pathlib import Path

SIMC = "6d15ee0b2d4fe7ee1ade0e080d9612b284c89e269c1db08407c5e49d846709d7"
UI = "386fb0e9dd8347ab6e5e414fd6a9ba029f19391618092a2e2df0abf728b0c337"


def verified(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Unexpected source {path}")
    return data.decode()


def replay(addon, ui):
    source = verified(addon, SIMC)
    frame = verified(ui, UI)
    guard = "local includeUpgrade = debugOutput and isUpgradeVendorOpen()"
    if source.count(guard) != 2:
        raise ValueError("Check vendor detection for worn and bag items")
    code = source[source.index("local function formatCosts"):source.index("-- =================== Item Information")]
    code += "\nItemUpgradeMixin={}\n"
    code += frame[frame.index("function ItemUpgradeMixin:GetTotalCostEntry"):frame.index("function ItemUpgradeMixin:CalculateTotalCostTable")]
    code += """
local open=false
Enum={PlayerInteractionType={ItemUpgrade=42}}
C_PlayerInteractionManager={IsInteractingWithNpcOfType=function(id) return open and id==42 end}
local function include(debugOutput)
  """ + guard + """
  return includeUpgrade
end
assert(not include(true))
open=true
assert(include(true) and not include(false))
local info, location
C_ItemUpgrade={
  CanUpgradeItem=function(loc)return loc==1 end,
  SetItemUpgradeFromLocation=function(loc)location=loc end,
  GetItemUpgradeItemInfo=function()assert(location==1) return info end,
  ClearItemUpgrade=function()location=nil end,
}
assert(getUpgradeComment(2)==nil)
local out={}
for _,first in ipairs({0,10,20}) do
  info={itemUpgradeable=true,currUpgrade=4,upgradeLevelInfos={{upgradeLevel=4}}}
  local totals,prev={},nil
  for i,cost in ipairs({first,20}) do
    local entry={currencyID=3445,cost=cost,discountInfo={isDiscounted=cost<20}}
    info.upgradeLevelInfos[i+1]={upgradeLevel=4+i,itemLevelIncrement=i*3,
        currencyCostsToUpgrade={entry},itemCostsToUpgrade={}}
    prev=ItemUpgradeMixin:GetTotalCostEntry(prev,entry)
    totals[i]=prev.cost
  end
  out[#out+1]=getUpgradeComment(1).." "..table.concat(totals,",")
  assert(location==nil)
end
return table.concat(out,";")
"""
    lua = c.CDLL("liblua5.3.so.0")
    lua.luaL_newstate.restype = c.c_void_p
    state = c.c_void_p(lua.luaL_newstate())
    if not state:
        raise MemoryError()
    try:
        lua.luaL_openlibs(state)
        lua.lua_tolstring.restype = c.c_char_p
        if lua.luaL_loadstring(state, code.encode()) or lua.lua_pcallk(state, 0, 1, 0, 0, None):
            raise ValueError(lua.lua_tolstring(state, -1, None))
        result = lua.lua_tolstring(state, -1, None).decode()
    finally:
        lua.lua_close(state)
    cases = []
    for row in result.split(";"):
        comment, totals = row.split()
        cases.append(dict(comment="# " + comment, totals=list(map(int, totals.split(",")))))
    if [case["totals"] for case in cases] != [[0, 20], [10, 30], [20, 40]]:
        raise ValueError("Changed rank accumulation")
    return dict(controlledCosts=True, personalReceipt=False, addonSHA256=SIMC, uiSHA256=UI,
                addon="52b37fef19ff1eba6eaf6336d93efdd735489459",
                ui="440c243e015489ff216f2f57a92530ee10643c2d", cases=cases)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("addon", "ui", "report"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    args.report.write_text(json.dumps(replay(args.addon, args.ui), indent=2) + "\n")
