# WowArcana Forever

Аддон для клиента Forever 1.60.1. Скопируйте папку `WowArcanaForever` в папку `Interface/AddOns` этой версии игры. Откройте личный банк персонажа 60-го уровня, дождитесь загрузки и введите `/warcanabank`. Скопируйте выделенный JSON. В нём есть имя, игровой мир, 17 слотов надетой экипировки и вещи из сумок и личного банка. Перед передачей проверьте содержимое. Аддон не хранит данные между сеансами и не отправляет их по сети.

Команда доступна вне боя. При изменении сумок или экипировки и при закрытии банка окно очищается. После такого изменения сделайте новую выгрузку. Вкладки банка отряда исключены. Если личный банк скрыт сторонним интерфейсом, стандартное окно банка должно быть открыто для чтения.

## Проверка

Формат проверяется командой `python3 scripts/forever-auction/verify_bank_export.py --out /tmp/forever-bank.json` из корня проекта с установленной liblua5.3. Используются контрольные ответы API. Проверку в клиенте нужно провести отдельно на персонаже с известным содержимым сумок и банка.

Сверка с кодом клиента Forever закреплена на версии [e52e9b1](https://github.com/Gethe/wow-ui-source/tree/e52e9b10ac9a55e7e3a7956f407da0872bf8a922/Interface/AddOns). В [BankFrame.lua](https://github.com/Gethe/wow-ui-source/blob/e52e9b10ac9a55e7e3a7956f407da0872bf8a922/Interface/AddOns/Blizzard_UIPanels_Game/Camelot/BankFrame.lua) личный банк читается через C_Bank.FetchPurchasedBankTabData. [Индексы контейнеров](https://github.com/Gethe/wow-ui-source/blob/e52e9b10ac9a55e7e3a7956f407da0872bf8a922/Interface/AddOns/Blizzard_APIDocumentationGenerated/BagIndexConstantsDocumentation.lua) разделяют сумки 0–4, личный банк 6–14 и вкладки отряда 15–23. Порядок экипировки, чары, случайное свойство и фамилия сверены с [WoWSims Exporter v3.2.22](https://github.com/wowsims/exporter/tree/v3.2.22/ExportStructures).
