"""Reproduce the bag wire format with pinned upstream Lua and controlled container links."""
import argparse
import ctypes as c
import hashlib
import json
from pathlib import Path

MODULES = {
    "Flavors/Forever/Flavor.lua":"95f699130d21a991e10d0e4a74a19734f48653ebd6b929bb3fba3ea9c851ee57",
    "Core/Json.lua":"91fc3b37f60764d2dee23129ee1fa434231c34144227d1c69a499b0862f1b8da",
    "ExportStructures/ItemSpec.lua":"c9f5e9d7472acbe20d225b392a84384479dbbe0ffae4f8e973749afc22b3ee5e",
    "ExportStructures/EquipmentSpec.lua":"5f723e6c2ef600abc1ad9c0b162e5915e858fbd894c82f3d3f5a5b18a2847b7e",
}
SETUP = '''
local env={IS_FOREVER=true}
env.RegisterFlavor=function(f) env.Flavor=f end
env.AddSpec=function() end
env.TreatItemAsPossibleUpgrade=function() return true end
function wipe(t) for k in pairs(t) do t[k]=nil end end
function strsplit(sep,s)
    local fields={}
    for part in (s..sep):gmatch("(.-)"..sep) do fields[#fields+1]=part end
    return table.unpack(fields)
end
NUM_BAG_SLOTS=4
local function link(id,enchant,suffix)
    return "|cnIQ4:|Hitem:"..id..":"..enchant..":0:0:0:0:"..suffix..":0:60:0:0|h[Control]|h|r"
end
local bags={[-1]={link(1234,0,0)},[5]={link(5678,0,0)},[0]={link(11118,0,13093),link(11118,0,13089)},[4]={link(18397,"",""),link(18397,0,0)}}
C_Container={
  GetContainerNumSlots=function(i)return #(bags[i] or {})end,
  GetContainerItemLink=function(i,j)return bags[i][j]end,
}
'''
ENCODE = '''
local gear=env.CreateEquipmentSpec()
gear:FillFromBagItems()
return env.JSONEncode(gear)
'''


def encode(source):
    # Execute only the exact bytes that passed verification. The game API,
    # including eligibility, is controlled here. No actual player data is used.
    parts=[SETUP]
    for name,pin in MODULES.items():
        raw=(source/name).read_bytes()
        if hashlib.sha256(raw).hexdigest()!=pin:
            raise ValueError(f"Unexpected WoWSims Exporter v3.2.22 module {name}")
        parts.append('do (function(...)\n'+raw.decode()+'\nend)("WowSimsExporter",env) end\n')
    lua=c.CDLL('liblua5.3.so.0')
    lua.luaL_newstate.restype=c.c_void_p
    state=c.c_void_p(lua.luaL_newstate())
    if not state:
        raise MemoryError()
    try:
        lua.luaL_openlibs(state)
        lua.lua_tolstring.restype=c.c_char_p
        if lua.luaL_loadstring(state,''.join(parts+[ENCODE]).encode()) or lua.lua_pcallk(state,0,1,0,0,None):
            raise ValueError(lua.lua_tolstring(state,-1,None))
        return json.loads(lua.lua_tolstring(state,-1,None))
    finally:
        lua.lua_close(state)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("report",type=Path)
    args=parser.parse_args()
    bags=encode(args.source)
    expected=dict(items=[dict(id=11118,enchant=0,random_suffix=x) for x in (13093,13089)]+
                        [dict(id=18397),dict(id=18397,enchant=0,random_suffix=0)])
    if bags!=expected:
        raise ValueError("Unexpected item, bank contents or changed fields")
    args.report.write_text(json.dumps(dict(exporter="v3.2.22",modules=MODULES,controlledContainers=True,
                                           personalExport=False,export=bags),indent=2)+"\n")
    print("PASS WoWSims Exporter bag serialization, two properties and two copies, bank excluded")
