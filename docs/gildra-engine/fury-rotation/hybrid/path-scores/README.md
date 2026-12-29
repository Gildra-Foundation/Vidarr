# Расчёт с надетыми предметами на всех проверочных путях Fury

Движок вернул конечный положительный DPS для **349 из 349 допустимых сочетаний профиля и талантов**. Ещё 313 сочетаний отклонены до расчёта по правилам дерева или кодирования. На [450 экспортах](../graph-cases/README.md) получается 662 сочетания, поскольку 212 экспортов уровня 90 проверены на двух персонажах. Допустимых экспортов 240.

| Профиль | Отказ по дереву | Рассчитано до исправления | Рассчитано после | Mountain Thane | Slayer |
| --- | ---: | ---: | ---: | ---: | ---: |
| Элкардия | 107 | 123 | 131 | 130 | 1 |
| MID1 | 103 | 109 | 109 | 1 | 108 |
| MID2 | 103 | 109 | 109 | 1 | 108 |

В [первом прогоне](before.tsv) на `35781a55` восемь путей без Recklessness получили `UnsupportedTalent(119139)`. После [изменения механики](../no-reck/README.md) они [прошли](scores.tsv). У остальных 654 строк результат сохранился побайтно. В том числе не изменились DPS и стандартная ошибка ранее рассчитанных 341 сочетания.

[Тест](../../../../../standalone/retail-formulas/tests/fury_path_scores.rs) заменяет только поле талантов. Он вызывает `Control::load_static`, проверяет явное исключение пяти рун Omnium у MID2 и передаёт надетый комплект в `Comparison::rank`. Условия M70, одна цель, 120 секунд, эффекты предметов и наборов выключены. В первом тесте 4 группы с seed 511803. Такая выборка проверяет возможность расчёта. По ней нельзя оценить точность модели.

## Сравнение при смене талантов

Во [втором тесте](pairs.tsv) снаряжение и раса остаются прежними. В каждой паре исходная и изменённая сборки используют общие 1024 группы с отдельным seed 976101. Оба теста повторяют вычисления с одним и четырьмя рабочими потоками. Для всех 349 расчётов и пяти пар совпали порядок, показатели прироста и битовые представления DPS и стандартных ошибок DPS.

| Профиль | Замена | Изменение DPS | Стандартная ошибка, п.п. |
| --- | --- | ---: | ---: |
| Элкардия | [Thunder Clap и Crashing Thunder](../profile-paths/thane-class-hero.simc) | −3,104% | 0,119 |
| Элкардия | [Reckless Abandon → Cold Steel, Hot Blood](../profile-paths/thane-spec.simc) | −2,955% | 0,154 |
| Элкардия | Recklessness → Hack and Slash | −5,138% | 0,130 |
| MID1 | Reckless Abandon → Bloodcraze | −3,331% | 0,089 |
| MID2 | Reckless Abandon → Bloodcraze | −3,745% | 0,089 |

Стандартная ошибка характеризует разброс выборки внутри модели. Независимая точность DPS, точность выбора экипировки и покрытие всего рынка здесь не оценивались. Внешних результатов боя и запусков симуляторов нет.

## Измерения и повторение

[Время и память](timing.tsv) относятся к двум тестам вместе с повторным расчётом при другом числе потоков. Каждый тест запущен отдельным процессом. Полный проход по 662 сочетаниям занял 10,287 с при 6,211 с CPU и пике 16 296 КиБ. Пять пар заняли 3,797 с при 5,628 с CPU и пике 17 044 КиБ. Это разовые замеры на общей нагруженной машине Xeon D-1520 с конкуренцией за CPU. Сборка и запись таблиц статических данных компилятором вне замера. Время запроса на подбор из этих чисел не следует.

Из `standalone/retail-formulas` на Linux x86_64, Rust и Cargo 1.100.1, Python 3.11.2. Версия данных 12.1.0.69587. Проверки включаются в release. При обычном запуске файлы результатов не создаются. Это дополнительно проверено в каталоге `/proc` с пустым окружением и запрещённой записью ненулевых файлов. [Скрипт измерения](measure.py) явным образом передаёт тестам временные пути и сравнивает содержимое с сохранёнными результатами.

```bash
set -eu
d=../../docs/gildra-engine/fury-rotation/hybrid/path-scores
sha256sum -c "$d/inputs.sha256"
(cd "$d" && sha256sum -c outputs.sha256)
out=$(mktemp -d)
cargo test --locked --offline --release --test fury_path_scores \
  --no-run --message-format=json > "$out/build.jsonl"
bin=$(python3 -c 'import json,sys
for item in map(json.loads,sys.stdin):
    if item.get("executable") and item["target"]["name"] == "fury_path_scores":
        print(item["executable"])' < "$out/build.jsonl")
(cd /proc && ulimit -f 0 && env -i HOME=/proc TMPDIR=/proc "$bin" --test-threads=1)
python3 -B "$d/measure.py" "$bin" "$out" > "$out/timing.tsv"
cat "$out/timing.tsv"
```

Чтобы воспроизвести первый прогон, к тому же тесту подключается старая библиотека Rust. Итоговая проверка обнаруживает восемь отказов и завершается кодом 101 после сохранения таблицы. Сверка файла обязательна.

```bash
git -C ../.. archive 35781a55 standalone/retail-formulas | tar -x -C "$out"
cargo build --locked --offline --release --lib --target-dir "$out/old" \
  --manifest-path "$out/standalone/retail-formulas/Cargo.toml"
rustc --edition 2021 --test -O tests/fury_path_scores.rs \
  --extern retail_formulas="$out/old/release/libretail_formulas.rlib" -o "$out/check-before"
code=0
VIDARR_PATH_SCORES="$out/before.tsv" "$out/check-before" --exact score_every_legal_path || code=$?
test "$code" -eq 101
cmp "$out/before.tsv" "$d/before.tsv"
```
