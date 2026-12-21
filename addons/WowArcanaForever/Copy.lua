local _, addon = ...
if not WOW_PROJECT_CAMELOT or WOW_PROJECT_ID ~= WOW_PROJECT_CAMELOT then return end

local ru = GetLocale() == "ruRU"
local panel, field
local function createPanel()
    panel = CreateFrame("Frame", "WowArcanaForeverCopy", UIParent, "BasicFrameTemplateWithInset")
    panel:SetSize(520, 265)
    panel:SetPoint("CENTER")
    panel:SetFrameStrata("DIALOG")
    panel:EnableMouse(true)
    panel.TitleText:SetText(ru and "WowArcana · Скопируйте текст (Ctrl+C)" or "WowArcana · Copy the text (Ctrl+C)")
    local scroll = CreateFrame("ScrollFrame", "WowArcanaForeverScroll", panel, "UIPanelScrollFrameTemplate")
    scroll:SetPoint("TOPLEFT", 16, -35)
    scroll:SetPoint("BOTTOMRIGHT", -36, 16)
    field = CreateFrame("EditBox", nil, scroll)
    field:SetMultiLine(true)
    field:SetAutoFocus(false)
    field:SetFontObject(ChatFontNormal)
    field:SetWidth(460)
    field:SetMaxLetters(0)
    field:SetScript("OnEscapePressed", function() panel:Hide() end)
    scroll:SetScrollChild(field)
    panel:SetScript("OnHide", function() field:ClearFocus(); field:SetText("") end)
    table.insert(UISpecialFrames, "WowArcanaForeverCopy")
    panel:RegisterEvent("BANKFRAME_CLOSED")
    panel:RegisterEvent("PLAYER_EQUIPMENT_CHANGED")
    panel:RegisterEvent("BAG_UPDATE_DELAYED")
    panel:SetScript("OnEvent", function(self) self:Hide() end)
end

SLASH_WOWARCANAFOREVER1 = "/warcanabank"
SlashCmdList.WOWARCANAFOREVER = function()
    if panel then panel:Hide() end
    if InCombatLockdown() then
        print(ru and "WowArcana · Дождитесь окончания боя." or "WowArcana · Wait until combat ends.")
        return
    end
    local ok, text = pcall(addon.Export)
    if not ok then
        local reason = tostring(text):match("([a-z ]+)$") or "inventory"
        print((ru and "WowArcana · Откройте личный банк персонажа 60-го уровня и дождитесь загрузки вещей."
            or "WowArcana · Open your level 60 character’s bank and wait for items to load.") .. " (" .. reason .. ")")
        return
    end
    if not panel then createPanel() end
    panel:Show()
    field:SetText(text)
    field:SetFocus()
    field:HighlightText()
end
