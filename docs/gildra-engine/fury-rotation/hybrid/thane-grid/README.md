# Две пары талантов Mountain Thane на MID1 и MID2

На одной цели в варианте M70 выбор Avatar вместо Bladestorm дал **+16,87–17,40%**. В этой [ротации](../../../../../standalone/retail-formulas/fury/rotation/hybrid.rs#L838-L840) Bladestorm за 120 с ни разу не применяется. При выборе Avatar добавляются три ручных применения. Сравнение не оценивает оптимальное использование Bladestorm в другом списке приоритетов.

## Совместное влияние

[Четыре полные сборки](../rank-paths/README.md) отличаются ровно в двух узлах. Сначала фиксируем один выбор и меняем только второй. В таблице приведены прирост в процентах к исходной сборке в строке и одна стандартная ошибка в процентных пунктах. У каждого столбца свой набор экипировки. Взяты 8 192 общие группы для каждой пары, seed 8493277. Выборочная неопределённость не включает систематическую ошибку модели.

| Что фиксировали | Что меняли | MID1 | MID2 |
|---|---|---:|---:|
| Bladestorm | Snap Induction → Flashing Skies | +6,150 ± 0,029 | +5,996 ± 0,027 |
| Avatar | Snap Induction → Flashing Skies | +5,719 ± 0,023 | +5,522 ± 0,021 |
| Snap Induction | Bladestorm → Avatar | +17,342 ± 0,029 | +17,400 ± 0,027 |
| Flashing Skies | Bladestorm → Avatar | +16,865 ± 0,028 | +16,874 ± 0,026 |

[Разбивка на части](details.tsv) показывает, почему единого процента на талант здесь недостаточно. На MID1 со Snap Induction при замене Bladestorm на Avatar время усиления выросло с 5,74 до 85,53 с. На MID2 с Flashing Skies оно выросло с 10,96 до 88,97 с. Фоновая активация доступна в обоих вариантах. На MID1 без ручной Avatar при переходе к Flashing Skies урон молний вырос с 1 925 до 3 877 DPS, а число Thunder Blast снизилось с 14,81 до 12,68. С ручной Avatar урон молний вырос с 2 633 до 5 637 DPS, число Thunder Blast изменилось с 16,61 до 16,95. [Совместная выдача зарядов](../../../../../standalone/retail-formulas/fury/rotation/hybrid/horizon/slayer/dynamic/thunder/joint.rs#L320) ограничена максимумом в два. [Flashing Skies](../../../../../standalone/retail-formulas/fury/thunder.rs#L469) добавляет молнию при Thunder Blast. Сумма процентов для двух замен с разными знаменателями не даёт общего прироста.

## Проверка и стоимость

[Драйвер Rust](verify.rs) проверяет совпадение остальных активных записей, уровень 90, расход всех очков и наличие Recklessness, Thunder Clap, Thunder Blast и Crashing Thunder. Заменяются только таланты, у MID2 явно исключены пять Omnium. Эффекты экипировки выключены. [16 парных оценок](gains.tsv) получены через Comparison. Повтор с seed 640321 и 4 096 группами даёт максимальное изменение **0,06134 п.п.** с округлением вверх. [Разность](check.csv) не превышает 1,72 объединённой стандартной ошибки независимых оценок. Это внутренняя проверка, внешнего эталона здесь нет.

В [двух замерах](time.csv) полный набор пар на восьми потоках занял 12,53–12,67 с, 70,29–70,55 с CPU и до 17,54 МиБ RSS. На одном потоке 42,40–44,13 с, 42,37–44,07 с CPU и до 16,65 МиБ. Вывод совпал побайтно. Первый замер сделан до добавления отдельного режима `details`, второй после. Время подготовки сборки Rust и отдельного расчёта четырёх вариантов через Horizon исключено. [Проверка](check.py) требует точного совпадения DPS на обеих сторонах всех пар с этим расчётом. Измерена стоимость всей диагностики с повторами, время рыночного поиска приводится [отдельно](../level-market/README.md).

## Повтор

Из `standalone/retail-formulas` на Linux, rustc 1.100.1, CPython 3.11.2, статические данные 12.1.0.69587. Нужен собранный локальный набор зависимостей.

```bash
set -eu
d=../../docs/gildra-engine/fury-rotation/hybrid/thane-grid
out=$(mktemp -d)
sha256sum -c "$d/inputs.sha256"
cargo build --offline --locked --release --lib
rustc -O --edition 2021 \
  --extern retail_formulas="${CARGO_TARGET_DIR:-target}/release/libretail_formulas.rlib" \
  "$d/verify.rs" -o "$out/grid"
PYTHONPATH=. python3 -B "$d/measure.py" "$out/grid" "$out/gains.tsv" > "$out/time.csv"
cmp "$out/gains.tsv" "$d/gains.tsv"
"$out/grid" 8 details > "$out/details.tsv"
cmp "$out/details.tsv" "$d/details.tsv"
python3 -B "$d/check.py" > "$out/check.csv"
diff -u "$d/check.csv" "$out/check.csv"
```
