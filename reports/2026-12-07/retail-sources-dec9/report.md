# Retail · проверка общедоступных журналов · 9 декабря

Для проверки танков и лекарей нужна запись боя с идентифицируемой версией 12.1.7 и событиями для соответствующей специализации. Среди 20 проверенных файлов подходящей записи не оказалось. Проверка охватывает два конкретных репозитория.

- В [Raider.IO Keystone.guru](https://github.com/RaiderIO/keystone.guru/tree/4cd5c3dd2007bdb5fc0fcad9c2e037363f5d41a7/tests/CombatLogs/mn_s1) прочитаны заголовки двух ZIP-архивов. Версия обеих записей 12.0.5. [Разбор этих боёв](../retail-role-logs/report.md) остаётся исторической проверкой.
- В [наборах для построения маршрутов второго сезона](https://github.com/RaiderIO/keystone.guru/tree/4cd5c3dd2007bdb5fc0fcad9c2e037363f5d41a7/tests/Feature/Controller/Api/V1/APICombatLogController/Fixtures) проверены 17 файлов JSON из четырёх папок. Нет заголовков BUILD_VERSION и отметок SPELL_HEAL или SPELL_DAMAGE. Из списка противников нельзя восстановить точную последовательность лечения и полученного урона.
- У [отдельного примера обработчика событий](https://github.com/javierGuerraDevelop/low-latency-event-processing-engine/blob/074613d6b7509c87181964568aaeb0e42194b70f/sample_logs/combat_log_sample.txt) версия 11.1.5.

[Доказательства](scan.json) содержат ссылки на конкретные ревизии, контрольные суммы и результат проверки версии. Содержимое боёв и сведения об участниках не сохранялись. Два запуска дали побайтово одинаковый JSON.

```bash
python3 scripts/verify_retail_log_sources.py /tmp/wowarcana-logs.json
cmp /tmp/wowarcana-logs.json "$REPORT/scan.json"
```
