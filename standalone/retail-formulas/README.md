# Формулы Retail

Библиотека читает локальные данные о заклинаниях, талантах и предметах. Из этого каталога запустите `cargo test --offline --tests --examples` для проверки формул и сборки команд рынка.

[Документация движка](../../docs/gildra-engine/README.md)

## Проверка Fury

`cargo run --locked --offline --release --example fury_expected` рассчитывает вклад Bloodthirst и Raging Blow по совместному распределению Enrage и зарядов на экипировке MID1 и MID2. Полный DPS персонажа и выбор покупок пока не поддерживаются. [Ограничения и результаты](../../docs/gildra-engine/README.md#состояние).
