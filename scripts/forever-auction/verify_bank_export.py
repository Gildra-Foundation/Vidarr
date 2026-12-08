"""Run the actual Forever exporter against controlled client API responses, never a personal bank."""
import argparse
import ctypes as c
from copy import deepcopy
import hashlib
import json
from pathlib import Path

from market_jobs import demos

SLOTS="HEAD NECK SHOULDER BACK CHEST WRIST HAND WAIST LEGS FEET FINGER1 FINGER2 TRINKET1 TRINKET2 MAINHAND OFFHAND RANGED".split()
IDS=[1,2,3,15,5,9,10,6,7,8,11,12,13,14,16,17,18]
SETUP=r'''
local addon={}
local function loadItem(id,enchant,suffix)
    return {itemID=id,stackCount=1,hyperlink="|cnIQ4:|Hitem:"..id..":"..enchant..":0:0:0:0:"..suffix..":0:60:0:0|h[Control]|h|r"}
end
local gear={}
WOW_PROJECT_CAMELOT=14
WOW_PROJECT_ID=WOW_PROJECT_CAMELOT
NUM_BAG_SLOTS=4
function UnitLevel() return 60 end
function UnitFullName() return "Control","Test" end
function UnitGUID() return "must-not-export" end
function GetPlayerInfoByGUID() return nil,nil,nil,nil,nil,nil,"ControlRealm" end
function GetNormalizedRealmName() return "Fallback" end
function GetRealmName() return "" end
function GetInventoryItemID(_,slot) return gear[slot] and gear[slot].itemID end
function GetInventoryItemLink(_,slot) return gear[slot] and gear[slot].hyperlink end
function strsplit(sep,s)
    local fields={}
    for part in (s..sep):gmatch("(.-)"..sep) do fields[#fields+1]=part end
    return table.unpack(fields)
end
Enum={BankType={Character=0,Account=2},BagIndex={CharacterBankTab_1=6,CharacterBankTab_9=14}}
BankFrame={IsShown=function()return true end}
local tabs={{ID=6,bankType=0},{ID=7,bankType=0},{ID=14,bankType=0}}
C_Bank={
    CanUseBank=function(t)return t==0 end,
    CanViewBank=function(t)return t==0 end,
    FetchPurchasedBankTabData=function(t)assert(t==0);return tabs end,
    FetchNumPurchasedBankTabs=function(t)assert(t==0);return 3 end,
}
local bags={[0]={loadItem(19147,0,0),loadItem(123,"","")},[4]={loadItem(11118,0,13089)},
            [6]={loadItem(19147,"","")},[14]={loadItem(11118,0,13093)},[15]={loadItem(12345,0,0)}}
C_Container={
    GetContainerNumSlots=function(bag)return #(bags[bag] or {})end,
    GetContainerNumFreeSlots=function()return 0 end,
    GetContainerItemInfo=function(bag,slot)return bags[bag][slot] end,
}
C_Item={GetItemInfoInstant=function(link)
    local id=tonumber(link:match("item:(%d+)"))
    return id,nil,nil,id==123 and "" or "INVTYPE_FINGER"
end}
function GetLocale() return "enUS" end
SlashCmdList={}
'''
COPY_TEST=r'''
local panel,field
local busy=false
function InCombatLockdown()return busy end
function print()end
UISpecialFrames={}
local function noop()end
function CreateFrame(kind,name,parent,template)
    local f={TitleText={SetText=noop},SetPoint=noop,SetSize=noop,SetFrameStrata=noop,EnableMouse=noop,
             SetMultiLine=noop,SetAutoFocus=noop,SetFontObject=noop,SetWidth=noop,SetMaxLetters=noop,SetScrollChild=noop,
             SetFocus=noop,ClearFocus=noop,events={}}
    function f:SetScript(key,fn) self[key]=fn end
    function f:RegisterEvent(event)self.events[event]=true end
    function f:Hide() self.shown=false; self:OnHide() end
    function f:Show() self.shown=true end
    function f:SetText(text)self.text=text end
    function f:HighlightText()self.selected=self.text end
    if kind=="Frame" then panel=f elseif kind=="EditBox" then field=f end
    return f
end
local command=SlashCmdList.WOWARCANAFOREVER
assert(SLASH_WOWARCANAFOREVER1=="/warcanabank")
busy=true
command()
assert(not panel)
busy=false
for _,event in ipairs({"BANKFRAME_CLOSED","PLAYER_EQUIPMENT_CHANGED","BAG_UPDATE_DELAYED"}) do
    command()
    assert(panel.shown and panel.events[event] and field.selected==addon.Export() and field.text==field.selected)
    panel:OnEvent(event)
    assert(not panel.shown and field.text=="")
end
command()
BankFrame=nil
command()
assert(not panel.shown and field.text=="")
return field.selected
'''


def execute(root,items,case="",command="return addon.Export()"):
    pieces=[SETUP]
    for slot,name,item in zip(IDS,SLOTS,items,strict=True):
        pieces.append(f"INVSLOT_{name}={slot}")
        if item:
            pieces.append(f'gear[{slot}]=loadItem({item["id"]},{item.get("enchant",0)},{item.get("randomSuffix",0)})')
    for file in ("Inventory.lua","Copy.lua"):
        pieces.extend(['do (function(...)',(root/file).read_text(),'end)("WowArcanaForever",addon) end'])
    script="\n".join([*pieces,case,command])
    lua=c.CDLL("liblua5.3.so.0")
    lua.luaL_newstate.restype=c.c_void_p
    state=c.c_void_p(lua.luaL_newstate())
    if not state:
        raise MemoryError()
    try:
        lua.luaL_openlibs(state)
        lua.lua_tolstring.restype=c.c_char_p
        if lua.luaL_loadstring(state,script.encode()) or lua.lua_pcallk(state,0,1,0,0,None):
            raise ValueError(lua.lua_tolstring(state,-1,None))
        return json.loads(lua.lua_tolstring(state,-1,None))
    finally:
        lua.lua_close(state)


def verify(root):
    items=deepcopy(demos()["mage-fire"]["raid"]["parties"][0]["players"][0]["equipment"]["items"])
    items[10:12]=[{},{}]
    expected=[dict(enchant=0,randomSuffix=0)|it if it else {} for it in items]
    data=execute(root,items)
    def row(bag,ident,suffix):
        return dict(bag=bag,slot=1,id=ident,enchant=0,randomSuffix=suffix)
    if data!=dict(format="wowarcana-bank-v1",edition="forever",name="Control Test",realm="ControlRealm",
                  level=60,equipped=expected,bags=[row(0,19147,0),row(4,11118,13089)],
                  bank=[row(6,19147,0),row(14,11118,13093)]):
        raise ValueError("Wrong bank, copy, position, modifier or character")
    if execute(root,items,command=COPY_TEST)!=data:
        raise ValueError("Copy panel selected the wrong snapshot")
    fallback=execute(root,items,'function UnitFullName() return "Герой","" end; function GetPlayerInfoByGUID() return nil end')
    if fallback!=data|dict(name="Герой",realm="Fallback"):
        raise ValueError("Incorrect surname or fallback realm")
    fails={
        "otherProject":"WOW_PROJECT_ID=1","wrongLevel":"function UnitLevel() return 59 end",
        "closed":"BankFrame=nil","unavailable":"C_Bank.CanUseBank=function()return false end",
        "partial":"tabs[3]=nil","duplicate":"tabs[3].ID=6","account":"tabs[3].bankType=2",
        "accountId":"tabs[3].ID=15","missingPrimary":"bags[6]=nil","unloaded":"bags[6][1].hyperlink=nil",
        "locked":"bags[14][1].isLocked=true","wrongId":"bags[6][1].itemID=1",
        "missingBagSlot":"C_Container.GetContainerItemInfo=function()return nil end",
        "missingGearLink":"function GetInventoryItemLink()return nil end",
        "unavailableRealm":'function GetPlayerInfoByGUID()return nil end;function GetNormalizedRealmName()return "" end',
        "unknownSuffix":"bags[6][1]=loadItem(11118,0,-12)","stack":"bags[6][1].stackCount=2",
        "socket":"bags[6][1].hyperlink='|Hitem:19147:0:123:0:0:0:0|h[Gem]|h|r'",
    }
    for key,case in fails.items():
        try:
            execute(root,items,case)
        except ValueError:
            continue
        raise ValueError(f"Unsafe snapshot accepted: {key}")
    names=("Inventory.lua","Copy.lua","WowArcanaForever.toc")
    return dict(controlledClient=True,personalExport=False,files={n:hashlib.sha256((root/n).read_bytes()).hexdigest()
                for n in names},rejected=list(fails),export=data)


if __name__=="__main__":
    ROOT=Path(__file__).resolve().parents[2]/"addons/WowArcanaForever"
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    evidence=verify(ROOT)
    args.out.write_text(json.dumps(evidence,indent=2,ensure_ascii=False)+"\n")
    print("PASS controlled Lua bank scan and",len(evidence["rejected"]),"rejected snapshots")
