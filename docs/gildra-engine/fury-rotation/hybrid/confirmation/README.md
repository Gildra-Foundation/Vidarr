# Бюджет потоков для независимого уточнения

У [GearCheck](../../../../../standalone/retail-formulas/fury/rotation/hybrid/gear.rs) появился метод `confirm_with_workers`. Для новой выборки он принимает свежий лимит потоков. Зафиксированные кандидаты, исходная точка сравнения и правило выделения непересекающегося диапазона групп сохраняются. Обычный `confirm` по умолчанию сохраняет прежний лимит. Нулевой бюджет и слишком маленькое уточнение отклоняются.

[Четыре модульные проверки](tests.txt) прошли. Для одного и того же спорного выбора на одной цели проверены равные результаты после увеличения с 32 до 64 групп при лимитах 1, 2 и 4 против штатных 3. Сравнение включает seed, DPS, погрешность выборки, исходные номера и все позиции рейтинга. Все [пять скомпилированных подмен](mutations.csv) обнаружены, оба контрольных запуска успешны. Выдача бюджета всей партии и фактическое время измеряются в вызывающей программе.

Из `standalone/retail-formulas`, Rust и Cargo 1.100.1, CPython 3.11.2, исходная версия `0fbbc545`.

```bash
set -eu
d=../../docs/gildra-engine/fury-rotation/hybrid/confirmation
out=$(mktemp -d)
cargo test --locked --offline --lib fury::rotation::hybrid::gear::tests::
PYTHONPATH=. CARGO_PROFILE_DEV_DEBUG=0 python3 -B "$d/mutations.py" "$out/mutations.csv" --suite grant
diff -u "$d/mutations.csv" "$out/mutations.csv"
```
