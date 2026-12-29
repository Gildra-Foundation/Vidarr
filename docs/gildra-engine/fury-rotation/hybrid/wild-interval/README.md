# Wild Strikes и отложенный стак Frenzy

После [проверки порядка одновременных ударов](../wild-sync/README.md) нашли ещё одно расхождение в часах. Если Wild Strikes заканчивается в ту же миллисекунду, когда приходит Frenzy, для оставшихся 755 мс замаха второй руки на тестовой паре 3,6 и 2,6 с получалось 888 мс вместо 885. Влияние на средний DPS в этой серии мало. Известное расхождение прироста на высоких рейтингах сохраняется.

## Изменение

[В переходе Rust](../../../../../standalone/retail-formulas/fury/rotation/hybrid/horizon/slayer/dynamic/step/interval.rs) часы M70 сначала учитывают истечение усиления, затем получение отложенного стака после четвёртого удара Rampage. Для остатка t в миллисекундах и множителей длительности a и b пересчёт руки равен floor(floor(t × b) / a). Для активного кулдауна применяется floor(t × (b / a)) с множителями скорости восстановления. Каждый переход округляется отдельно. Даже замена истёкшего стака Frenzy новым может изменить остаток кулдауна с 1 мс до нуля. Дробные часы не менялись. Пересчёт детерминирован, дополнительных случайных величин и состояний нет.

Порядок проверен по исходникам M70 версии 18428cd3902412abc8ee274d19567d603e674e66. В engine/sim/event_manager.cpp, строки 114–162, равные сроки упорядочены по номеру назначения. В проверенных случаях истечение было назначено раньше отложенного усиления. В engine/buff/buff.cpp, строки 2275–2277, 2738–2741, 2979–2982 и 3301–3312, каждое изменение скорости вызывает корректировку. Выражения времени взяты из engine/action/attack.cpp, строки 335–364, и engine/sim/cooldown.cpp, строки 209–246. Порядок нескольких одновременных истечений между собой и порядок иных эффектов в одну миллисекунду требуют отдельной проверки.

[Четыре новых теста](../../../../../standalone/retail-formulas/fury/rotation/hybrid/horizon/slayer/dynamic/step/interval/overlap.rs) воспроизводят границы и проверяют 1 632 сочетания для Slayer и Mountain Thane. Восемь наборов периодов от 1 600 до 4 000 мс на ветку, рейтинг скорости от 500 до 1 049, три варианта истечения и по 34 пары остатков. Порядок рук в контроле определяется номерами переназначений. Отдельно проверено совместное распределение критов обеих рук и сброса Raging Blow, активация Surge of Adrenaline и сохранение остатка предыдущего заряда. Проверка использует заданные одноручные вероятности и шанс сброса. Она не устанавливает их точность относительно игры.

В [исходной сборке](old.txt) три теста из четырёх упали, проверка сбросов прошла. После изменения прошли [77 тестов динамики](new.txt). [Все шесть собранных мутаций](mutations.csv) обнаружены, исходная и восстановленная копии прошли четыре теста. Пути сборки и номера потоков в журналах удалены.

## Контроли

Изолированная база 56937dca включает da636b69. [Измеритель](probe.py) берёт случай 112224 из fury_slayer_static, человек, Slayer, 150 секунд, seed 548033. Рейтинги меняются с 130, 32, 0, 0 до 550 по всем четырём характеристикам. Для двух дополнительных синтетических пар меняется только поле скорости оружия. Остальные параметры оружия сохранены для изоляции эффекта. Эти пары не представляют реальные предметы. Прогнозы [до](before/36-36.csv) и [после](after/36-36.csv) используют одинаковые входы. Изменение прироста в последнем столбце относится к двум версиям Rust.

| Периоды, с | Группы | DPS при базовых рейтингах | DPS при высоких рейтингах | Прирост | Изменение, п.п. |
|---|---:|---:|---:|---:|---:|
| [3,6 и 2,6](after/36-26.csv) | 8 192 | 16 937,06 | 27 603,88 | 62,9792% | +0,00037 |
| [2,6 и 3,6](after/26-36.csv) | 8 192 | 17 032,95 | 27 782,45 | 63,1100% | −0,00034 |
| [3,6 и 3,6](after/36-36.csv) | 65 536 | 16 844,56 | 27 434,80 | 62,8704% | −0,00001 |

Сопоставимая [архивная проверка](../slayer-static/wild-strikes/README.md) есть только для 3,6 и 3,6 с. После фиксации прогноза получен [остаток](summary.csv) −36,29 DPS при высоких рейтингах, включая −4,34 DPS автоатак и −12,58 DPS Raging Blow и Crushing Blow вместе. Изменение модели дало +0,017 DPS. Прирост в архиве 63,1606%, разница −0,2902 п.п. при объединённой стандартной ошибке 0,1462 п.п. Ошибка рассчитана по линейному приближению для отношения двух независимых архивных оценок и по парной оценке Rust. Этот ранее выбранный пример выше порога 0,2 п.п. Он не подтверждает систематическую причину расхождения. Внешние симуляторы не запускались.

Время от запуска до выхода измерено для пары рейтингов на 65 536 группах. На двух потоках [до изменения](before/times.jsonl) 23,34 с, CPU 45,12 с. [После](after/times.jsonl) с [двумя](after/repeat2.jsonl) [повторами](after/repeat3.jsonl) медиана 23,83 с, диапазон 23,83–39,13 с, CPU 45,65–57,09 с, пик RSS 17 256 КиБ. [Один поток](single/times.jsonl) дал 58,90 с, CPU 49,32 с. CSV всех пар побайтово совпадают между повторами и числом потоков. На процессорах 4 и 5 параллельно выполнялись другие задачи, в том числе сборки мутантов при однопоточном контроле. Эти замеры не позволяют судить о стоимости самой поправки. Время подбора экипировки здесь не измерялось.

## Воспроизведение

Из standalone/retail-formulas на ревизии отчёта. Linux x86_64, Intel Xeon D-1520, Rust и Cargo 1.100.1, CPython 3.11.2. Сравнение архива выполняется последней командой.

```bash
set -eu
d=$(realpath ../../docs/gildra-engine/fury-rotation/hybrid/wild-interval)
out=$(mktemp -d)
sha256sum -c "$d/inputs.sha256"
git -C ../.. archive 56937dca standalone/retail-formulas standalone/fury-poc/hero.simc \
  standalone/fury-poc/inputs/MID1.simc standalone/fury-poc/inputs/MID2.simc \
  packages/gear-core | tar -xf - -C "$out"
export CARGO_BUILD_JOBS=2 CARGO_PROFILE_TEST_DEBUG=0 CARGO_TARGET_DIR="$out/target"
root=$PWD
(
  cd "$out/standalone/retail-formulas"
  export PYTHONPATH=.
  q=fury/rotation/hybrid/horizon/slayer/dynamic/step/interval
  mkdir -p "$q"
  cp "$root/$q/overlap.rs" "$q/"
  printf '\n#[cfg(test)]\nmod overlap;\n' >> "$q.rs"
  code=0
  cargo test --offline --locked --lib -- 'dynamic::step::interval::overlap::' --test-threads=1 > "$out/old.log" 2>&1 || code=$?
  test "$code" -eq 101
  grep 'FAILED. 1 passed; 3 failed;' "$out/old.log"
  python3 -B "$d/probe.py"
  exe="$out/target/release/examples/wild_interval"
  for mode in before after; do
    if test "$mode" = after; then
      cp "$root/$q.rs" "$q.rs"
      cargo test --offline --locked --lib -- 'dynamic::' --test-threads=2
    fi
    cargo build --offline --locked --release --example wild_interval --features slayer-audit
    python3 -B "$d/probe.py" "$exe" "$out/$mode" 2
    for p in 36-26 26-36 36-36; do cmp "$d/$mode/$p.csv" "$out/$mode/$p.csv"; done
  done
  for n in 1 2 3; do
    workers=2
    if test "$n" = 1; then workers=1; fi
    python3 -B "$d/probe.py" "$exe" "$out/repeat$n" "$workers"
    for p in 36-26 26-36 36-36; do cmp "$d/after/$p.csv" "$out/repeat$n/$p.csv"; done
  done
  python3 -B "$d/mutations.py" "$out/mutations.csv" --suite wild_interval
  diff -u "$d/mutations.csv" "$out/mutations.csv"
)
git show 4b219e81:standalone/retail-formulas/tests/class.csv | grep -E '^(case,|112224,)' | \
  python3 -B "$d/summarize.py" "$out" | diff -u "$d/summary.csv" -
```
