# Аукцион Forever, четыре контрольных профиля

В index.html можно открыть список лотов у каждой из восьми рекомендаций. Момент снимка EU Normal Alliance 110 — 28 ноября 2026, 11:22:01 Europe/Warsaw. snapshot.json.gz содержит исходные 140 447 записей. SHA-256 исходного JSON после распаковки f10646e9e058172c3fe957ebdcb0ea59838a0742e5ccaeb6915e58c8ae98e56b.

assemble.py сверяет номера лотов, идентификаторы предметов и цену каждой покупки в исходном снимке, проверяет отсутствие повторов и общий предел расходов 10 000 золота для каждой сборки. render.py превращает shopping.json в автономную страницу. DPS относится к фиктивным персонажам и фиксированным боям на одну цель.

Методики и данные лежат в соседних каталогах forever-fury-all, forever-rogue, forever-mage и forever-hunter. Использованы [ForeverSims](https://github.com/BGannon2/foreversims/tree/ea291ead6723893c4e491197b2b6eb0fcb7b35a7), [WoWSims Forever](https://github.com/wowsims/forever/tree/3e8c0ec07c76c20a0ca36284ecfc42a236276aa2) и [снимок карточек предметов Forever](https://github.com/Napalmsteak/WoW-Classic-Item-Caches/tree/7796d3ddcadc246e2e2e5ed6bb166856eac772d7).
