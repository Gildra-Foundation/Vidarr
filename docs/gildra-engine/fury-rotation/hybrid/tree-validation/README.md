# Проверка пути талантов и уровня персонажа

В [экспорте Элкардии](../../../../../standalone/fury-poc/hero.simc) биты 578–581 для узла 110412 равны `1100`. Узел выбран и куплен, частичный ранг и выбор альтернативы отсутствуют. Числа 4 в этих битах нет. Старый декодер подставлял последний ранг всего дерева и выдавал ещё три очка специализации. Теперь [декодер](../../../../../standalone/retail-formulas/loadout.rs) сначала применяет максимум доступного уровня и только потом разбивает узел на последовательные записи.

Так устроены [экспорт](https://github.com/Gethe/wow-ui-source/blob/a89e9d0ceb7f6cd31e8fc5ca7df1a338ac0b1b58/Interface/AddOns/Blizzard_PlayerSpells/ClassTalents/Blizzard_ClassTalentImportExport.lua#L75-L78) и [импорт](https://github.com/Gethe/wow-ui-source/blob/a89e9d0ceb7f6cd31e8fc5ca7df1a338ac0b1b58/Interface/AddOns/Blizzard_PlayerSpells/ClassTalents/Blizzard_ClassTalentImportExport.lua#L365-L374) в интерфейсе клиента. В описании API [различаются текущий и полный максимумы](https://github.com/Gethe/wow-ui-source/blob/a89e9d0ceb7f6cd31e8fc5ca7df1a338ac0b1b58/Interface/AddOns/Blizzard_APIDocumentationGenerated/SharedTraitsDocumentation.lua#L1030-L1031).

| Уровень | Класс | Специализация | Герои | Ранги Rampaging Berserker при полном выборе |
|---|---:|---:|---:|---|
| 81 | 31 | 31 | 10 | 137004 × 1 |
| 90 | 34 | 34 | 13 | 137004 × 1, 137003 × 2, 137002 × 1 |

[Проверка Rust](../../../../../standalone/retail-formulas/fury/tree.rs) принимает версию 2 специализации 72 с закреплённым заголовком. Нулевой идентификатор разрешён только у исходного значения MID на уровне 90. Валидатор сверяет бесплатные узлы, ранг каждого предшественника, очки до каждого порога, выбор героической ветки и дополнительные требования Thunder Clap. Можно оставлять очки свободными. Платные узлы неактивной ветки считаются неподдерживаемым вводом, оба бесплатных корня допустимы. Для уровней 81–90 принята [очерёдность выдачи очков](https://kluntjewalker.de/werkzeuge/wow-talentrechner/?klasse=paladin) специализация, класс, герой. Максимумы узла меняются на 81, 84 и 90 по [статическим данным 12.1.0.69587](../tree-data/README.md). На промежуточных уровнях проверена таблица пределов, исходные профили есть только для 81 и 90. Общий декодер без уровня оставлен для исторических расчётов.

[Три теста](tests.txt) сверяют каталог, границы всех десяти уровней и [450 независимо собранных экспортов](../graph-cases/README.md). Решения совпали для 240 разрешённых и 210 отклонённых. В [первом прогоне](initial.csv) обнаружено 17 из 18 мутаций. Пропущенный бесплатный узел блокировал потомков даже с отключённой проверкой выдачи. Добавлена проверка конкретной ошибки MissingGrant для всех шести таких входов. [Повторный прогон](mutations.csv) обнаружил все 18 изменений. Исходная и восстановленная версии прошли. Проверена законность пути в пределах принятых правил. Поддержка урона и ротации проверяется отдельно.

## Воспроизведение

Из `standalone/retail-formulas`, Rust и Cargo 1.100.1, CPython 3.11.2, исходный набор `c69bb45d`. Для первого прогона временно убрать блок `if category == "missing_grant"` только в тесте.

```bash
set -eu
d=../../docs/gildra-engine/fury-rotation/hybrid/tree-validation
out=$(mktemp -d)
cargo test --locked --offline --lib fury::tree::tests:: -- --nocapture --test-threads=1
PYTHONPATH=. CARGO_PROFILE_DEV_DEBUG=0 python3 -B "$d/mutations.py" "$out/mutations.csv"
diff -u "$d/mutations.csv" "$out/mutations.csv"
```
