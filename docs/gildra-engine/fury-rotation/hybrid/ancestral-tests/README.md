# Проверяемость расчёта Fury после Fireblood и Ancestral Call

Рабочий код 0194a21c, снимок правил M70, Rust 1.100.1, CPython 3.11.2, Linux x86_64. Сохранены [список тестов](tests.csv), [сводка версий](summary.txt) и [хеши повторных прогнозов](replay.txt).

- **893 теста Rust прошли.** В формулах 803, в рыночном пакете 88 обычных и два отдельных ресурсоёмких теста. Проверка не складывает два запуска одной проверки. Названия двух отложенных тестов должны точно совпадать с именами прошедших в отдельном запуске. Конфигурация `slayer-audit` дополнительно проверена на сборку.
- **56 из 56 изменений Rust обнаружены тестами.** Подсчёт охватывает [характеристики](../ancestral-stats/README.md), [таблицы](../ancestral-tables/README.md), [отбор](../ancestral-priority/README.md), [совместное состояние](../ancestral-clock/README.md), [маски рынка](../ancestral-market/README.md) и [порядок равных рейтингов](../ancestral-order/README.md). Для каждой серии сопоставлены исходная и восстановленная версии, число запущенных тестов, код завершения и упавшие тесты. Это проверка конкретных изменений на соответствующих ревизиях. До установления порядка по закреплённой версии действовал явный отказ при ничьей.
- Отдельно проверены четыре искажения [независимого перебора](../ancestral-market-cutoffs/README.md), 12 мутаций [источников](../ancestral-sources/README.md) и восемь [модели сортировки](../ancestral-ties/README.md). Эти проверки не включены в счётчик мутаций Rust.
- **389 записей манифестов** сверены непосредственно с соответствующими ревизиями Git. Один файл может входить в несколько манифестов. После изменения порядка равных рейтингов повторены [контрольные прогнозы](../ancestral-control/README.md) и [серии на разных seed](../ancestral-groups/README.md). Все 32 выходных файла совпали побайтно. Время и RSS в сравнение байтов не входят.

Рыночные результаты разделены на [первый прогон](../ancestral-queue/README.md), [проверку всех рейтингов](../ancestral-market-order/README.md), [повтор США 1151](../ancestral-resolution/README.md), [двойную покупку на США 3693](../ancestral-double/README.md) и [свежие пары](../ancestral-helmet/README.md). Тесты не устанавливают точность всех взаимодействий талантов, полный охват рынка или соответствие DPS игре. [Статическая проверка Nightborne](../nightborne-schools/README.md) ещё не включает допуск расы в движок.

## Повтор

Из `standalone/retail-market` при наличии истории ветки, закреплённых данных и локальных зависимостей Rust. Первые две проверки работают без пересборки. По отдельным сериям мутаций команды приведены в соответствующих отчётах.

```bash
set -euo pipefail
w=../../docs/gildra-engine/fury-rotation/hybrid/ancestral-tests
o=$(mktemp -d)
sha256sum --quiet -c "$w/inputs.sha256"
python3 -B "$w/verify.py" | diff -u "$w/summary.txt" -
(cd ../retail-formulas && cargo test --release --locked --offline --tests --no-fail-fast -j2 -- --test-threads=2) > "$o/formulas.log" 2>&1
(cd ../retail-formulas && cargo check --offline --locked --tests --features slayer-audit -j2)
cargo test --release --locked --offline -j2 -- --ignored --show-output --test-threads=1 > "$o/ignored.log" 2>&1
cargo test --release --locked --offline -j2 -- --show-output --test-threads=2 > "$o/testall.log" 2>&1
python3 -B "$w/verify.py" "$o" | diff -u "$w/tests.csv" -
cd ../retail-formulas
export CARGO_TARGET_DIR="$o/replay"
cargo build --release --offline --locked --lib -j2
lib=$(find "$CARGO_TARGET_DIR/release" -name 'libretail_formulas-*.rlib' | head -1)
rustc -O --edition 2021 --extern retail_formulas="$lib" "$w/../ancestral-control/verify.rs" -o "$o/check"
python3 -B "$w/replay.py" "$o/check" | diff -u "$w/replay.txt" -
```
