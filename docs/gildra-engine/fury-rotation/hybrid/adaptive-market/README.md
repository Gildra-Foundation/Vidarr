# Длина повторной проверки в рабочем подборе

В `checked.json` для каждой пятёрки сохраняем `contrasts.next_groups` до начала второй проверки. Значение null означает, что повтор не нужен. Остальные значения соответствуют [правилу отрыва](../confirmation-budget/README.md). На первом проходе сравниваем всех соперников с лидером, включая надетый комплект. После уточнения сравниваем их заново с новым лидером и исходным порогом 3,2 стандартной ошибки. Третьего прохода нет. Если граница всё ещё пересекает ноль, итог явно помечен `unresolved`.

Каждый блок в `resources.json` содержит `vector_groups`. Это число пар из отдельного набора характеристик и номера группы с учётом [общих участков](../verified-prefixes/README.md). Число не равно времени, потраченному на расчёт. При разбиении на блоки по-прежнему минимизируем число различных входов. Для нескольких блоков с разными длинами это не доказывает минимальность суммы длин.

## Интеграционный контроль

В `tests/precision.rs` взяты Элкардия, seed 56113 и 8 групп для короткого регрессионного теста. Четыре задания используют снимки США 3676, США 1151 с нулевым и ненулевым бюджетами и ЕС 1403. Порядок длин — 32, без повтора, 16, 32. Проверены три потока против четырёх отдельных однопоточных запусков. Файлы прогнозов и обеих проверок совпали побайтово. В первом блоке 13 × 8 = 104 оценки, во втором 8 × 32 + 5 × 16 = 336. У всех трёх повторов сохранилась неопределённость. Такое малое N годится только для проверки поведения.

[Сводка](check.txt) охватывает [47 наборов тестов](tests.csv) и 58 изменений рабочих исходников Rust, в том числе [семь в командной строке](mutations.csv). Все изменённые программы собрались, затем упали на проверках. Исходные и восстановленные версии прошли. Тяжёлый тест переписи запущен отдельно. На 428 022 строках для каждого из трёх профилей вновь получены те же [счётчики решений](../owned-price/summary.txt), [разбивка](../owned-price/rows.csv) и [причины](../owned-price/reasons.csv). Это проверяет классификацию. Рейтинг покупок по-прежнему рассчитан для двух слотов.

## Воспроизведение

Из `standalone/retail-market`, Linux x86_64, Rust и Cargo 1.100.1, Python 3, локальные снимки и зависимости. У проверяющего скрипта сохранена поддержка старых файлов без объявленной длины. Для них длительность повтора всегда 4N.

```bash
set -eu
d=../../docs/gildra-engine/fury-rotation/hybrid
q=$d/adaptive-market
o=$(mktemp -d)
sha256sum -c "$q/inputs.sha256"
export CARGO_BUILD_JOBS=2
(cd ../retail-formulas && cargo test --release --locked --offline --tests --no-fail-fast -- --test-threads=2) >"$o/core.log" 2>&1
cargo test --release --locked --offline --no-fail-fast -- --test-threads=1 >"$o/market.log" 2>&1
cargo test --release --locked --offline --lib -- --ignored --nocapture --test-threads=1 >"$o/census.log" 2>&1
python3 -B "$q/tests.py" "$o/core.log" "$o/market.log" "$o/census.log" | diff -u "$q/tests.csv" -
python3 -B "$q/mutations.py" > "$o/mutations.csv"
cmp "$q/mutations.csv" "$o/mutations.csv"
python3 -B "$q/tests.py" | diff -u "$q/check.txt" -
python3 -B "$d/party-market/test_check.py"
python3 -B "$d/owned-price/summarize.py" "$o/census.log" "$o" >"$o/summary.txt"
for f in summary.txt rows.csv reasons.csv; do cmp "$d/owned-price/$f" "$o/$f"; done
```
