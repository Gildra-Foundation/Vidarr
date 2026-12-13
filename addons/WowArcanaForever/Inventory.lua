local _, addon = ...
local function quote(value)
    assert(type(value) == "string" and value ~= "" and not value:find("%c"), "identity")
    return '"' .. value:gsub('\\', '\\\\'):gsub('"', '\\"') .. '"'
end

local function item(link, expected, location)
    -- Modern quality colours may contain a colon before the item string.
    local text = assert(link:match("|H(item:[%d:%-]+)|h"), "link")
    local _, id, enchant, g1, g2, g3, g4, suffix = strsplit(":", text)
    local function number(s)
        if s == "" then return 0 end
        assert(s and s:match("^%d+$"), "modifier")
        return tonumber(s)
    end
    assert(number(id) == expected and expected > 0, "identity")
    assert(number(g1)+number(g2)+number(g3)+number(g4) == 0, "gems")
    return string.format('{"id":%d,"enchant":%d,"randomSuffix":%d%s}', expected, number(enchant),
        number(suffix), location or "")
end

function addon.Export()
    assert(WOW_PROJECT_CAMELOT and WOW_PROJECT_ID == WOW_PROJECT_CAMELOT, "edition")
    assert(UnitLevel("player") == 60, "level")
    local character = Enum.BankType.Character
    local function available()
        return BankFrame and BankFrame:IsShown() and C_Bank.CanViewBank(character)
            and C_Bank.CanUseBank(character)
    end
    assert(available(), "bank")
    local tabs = C_Bank.FetchPurchasedBankTabData(character)
    assert(tabs and #tabs > 0 and #tabs == C_Bank.FetchNumPurchasedBankTabs(character), "tabs")
    local order = {INVSLOT_HEAD, INVSLOT_NECK, INVSLOT_SHOULDER, INVSLOT_BACK,
        INVSLOT_CHEST, INVSLOT_WRIST, INVSLOT_HAND, INVSLOT_WAIST, INVSLOT_LEGS,
        INVSLOT_FEET, INVSLOT_FINGER1, INVSLOT_FINGER2, INVSLOT_TRINKET1, INVSLOT_TRINKET2,
        INVSLOT_MAINHAND, INVSLOT_OFFHAND, INVSLOT_RANGED}
    local equipment, bags, bank, visited = {}, {}, {}, {}
    for i = 1, 17 do
        local slot = assert(order[i], "slot")
        local id = GetInventoryItemID("player", slot)
        local link = GetInventoryItemLink("player", slot)
        assert((not id and not link) or (id and link), "equipped")
        equipment[i] = id and item(link, id) or "{}"
    end
    local function scan(bag, output)
        assert(type(bag) == "number" and not visited[bag], "duplicate")
        visited[bag] = true
        local slots = C_Container.GetContainerNumSlots(bag)
        if slots == 0 then return end -- a purchased bank bag slot may have no bag
        local occupied = 0
        for slot = 1, slots do
            local info = C_Container.GetContainerItemInfo(bag, slot)
            if info then
                occupied = occupied + 1
                assert(not info.isLocked and info.hyperlink, "locked")
                local id, _, _, loc = C_Item.GetItemInfoInstant(info.hyperlink)
                assert(id and id == info.itemID and loc, "unloaded")
                if loc ~= "" and loc ~= "INVTYPE_NON_EQUIP_IGNORE" and loc ~= "INVTYPE_BAG"
                    and loc ~= "INVTYPE_QUIVER" and loc ~= "INVTYPE_AMMO" and loc ~= "INVTYPE_TABARD"
                    and loc ~= "INVTYPE_BODY" then
                    assert(info.stackCount == 1, "stack")
                    output[#output+1] = item(info.hyperlink, id, string.format(',"bag":%d,"slot":%d',bag,slot))
                end
            end
        end
        assert(occupied + C_Container.GetContainerNumFreeSlots(bag) == slots, "incomplete")
    end
    assert(C_Container.GetContainerNumSlots(0) > 0, "backpack")
    assert(NUM_BAG_SLOTS == 4, "bag layout")
    for bag = 0, NUM_BAG_SLOTS do scan(bag, bags) end
    local primary = Enum.BagIndex.CharacterBankTab_1
    assert(primary and C_Container.GetContainerNumSlots(primary) > 0, "primary")
    for _, tab in ipairs(tabs) do
        assert(tab.bankType == character and tab.ID >= primary and tab.ID <= Enum.BagIndex.CharacterBankTab_9, "bank type")
        scan(tab.ID, bank)
    end
    assert(visited[primary] and primary > NUM_BAG_SLOTS and available(), "bank")
    assert(#bags + #bank <= 512, "size")
    -- In Forever the second UnitFullName value is a surname.
    local first, last = UnitFullName("player")
    local name = last and last ~= "" and (first .. " " .. last) or first
    local realm = select(7, GetPlayerInfoByGUID(UnitGUID("player")))
    if not realm or realm == "" then realm = GetNormalizedRealmName() end
    if not realm or realm == "" then realm = GetRealmName() end
    return string.format('{"format":"wowarcana-bank-v1","edition":"forever","level":60,"name":%s,"realm":%s,"equipped":[%s],"bags":[%s],"bank":[%s]}',
        quote(name), quote(realm), table.concat(equipment,","),
        table.concat(bags,","), table.concat(bank,","))
end
