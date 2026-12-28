# Reckless Abandon в ротации Fury

В 12 парах средняя абсолютная ошибка **прироста DPS составила 0,0691 п.п.**, максимум 0,1365 п.п. Ошибка общего DPS с талантом в среднем по модулю составила **0,373%** (63,30 DPS), максимум 1,110%. Близкая оценка прироста частично объясняется тем, что ошибки до и после добавления таланта компенсируются.

## Условия и сравнение

Ревизия `70ad7b40`. Rust сохранил оба прогноза при [100%](abandon-100.csv) и [15%](abandon-15.csv) здоровья до [проверки в SimC](abandon-reference.csv). У двух профилей уровня 90 одна цель уровня 93 с бронёй 1470, атаки со спины и синхронное оружие со скоростью 3,6 с. Нет героических талантов, Sudden Death, проков предметов, рейдовых бафов, расходников и задержек. Шаг ярости 5, одна фаза автоатак. В SimC M70 `18428cd` с Live DBC `12.1.0.69587` проведено по 300 боёв по 1260 с после прогрева, один поток, seed 301901. Здоровье цели фиксировано, Execute доступен только при 15%.

Из [предыдущей серии](../cooldowns/cooldowns-reference.csv) взяты случаи с Recklessness на тех же профилях и списках приоритетов. Для Slayer использован только Recklessness, для Thane проверены варианты с Avatar и без него. Четыре случая с одним Avatar исключены. В каждой паре изменены только талант 119139 и правила выбора Bloodbath и Crushing Blow.

Для Rust и SimC отдельно вычислен прирост `100 × (DPS с талантом / DPS без таланта − 1)`. Ошибка прироста равна разности этих значений в процентных пунктах. Ошибка общего DPS равна `100 × (Rust / SimC − 1)`. У каждой пары одинаковый вес.

| Здоровье | Пар | Ошибка прироста, средняя / максимум по модулю | Ошибка DPS, средняя / максимум по модулю | Время Rust | Пик RSS |
|---|---:|---:|---:|---:|---:|
| 100% | 6 | 0,0541 / 0,1362 п.п. | 0,386% / 0,501% | 4,476 с | 27 344 КиБ |
| 15% | 6 | 0,0840 / 0,1365 п.п. | 0,360% / 1,110% | 8,020 с | 44 412 КиБ |

Наибольшая ошибка прироста получилась у high Thane с Avatar при 15% здоровья. Rust дал +7,2980%, SimC +7,1615%. У low Slayer при 15% ошибка общего DPS равна +1,110%, а ошибка прироста всего −0,0237 п.п. До добавления таланта модель уже завышала DPS на 1,133%.

По [замерам](measurements.csv), Rust затратил 12,496 с на 12 прогнозов. Внешняя проверка с запуском SimC и разбором отчётов заняла 31,477 с, пик RSS составил 135 096 КиБ. Отношение времени 2,52× относится только к текущей серии. Расчёт исходных пар без таланта в это время не включён.

## Прямой урон, кровотечение и ярость

Под Recklessness вместо Bloodthirst и Raging Blow доступны Bloodbath и Crushing Blow. Для Crushing Blow учтён суммарный урон обеих рук из родительской строки 335097. Прямой удар Bloodbath 335096 и [кровотечение 113344](../../../../standalone/retail-formulas/fury/bloodbath.rs) посчитаны раздельно. Повторное наложение добавляет 6 секунд, сохраняя фазу тиков с периодом 3 секунды. В этих контролях SimC зафиксировал по два тика на применение. В таблице приведены средние по 12 случаям.

| Источник | Применений или тиков в минуту, Rust / SimC | DPS, Rust / SimC | Средняя абсолютная ошибка, DPS |
|---|---:|---:|---:|
| Bloodbath, прямой удар | 1,915 / 1,926 | 958,73 / 954,41 | 8,96 |
| Bloodbath, тики | 3,830 / 3,852 | 470,58 / 473,53 | 4,67 |
| Crushing Blow | 1,899 / 1,965 | 961,93 / 988,95 | 27,89 |

При активации Recklessness до ограничения начисляется 50 ярости. [Адаптер](../../../../standalone/retail-formulas/verify_fury_abandon.py) проверяет баланс поступлений, потерь, расхода и остатка. Счётчики по источникам включают прогрев, поэтому для потерь от активации в 300 зачётных боях известен диапазон. Во всех 12 случаях прогноз выходит за него. Например, у low Slayer при 15% Rust дал 0,01436 потерянной ярости в секунду, SimC — от 0,00394 до 0,00395. Эти границы отражают неопределённость от прогрева и не учитывают статистическую погрешность.

Стационарная модель и конечные бои охватывают две отдельные фазы и сокращённые наборы талантов. Эти данные не оценивают переход между фазами, полные сборки или точность подбора экипировки.

## Воспроизведение

Офлайн-проверка из корня репозитория сверяет SHA-256, состав обеих серий, подписи профилей, урон и расход ярости. Затем исключает ровно одно добавление таланта и соответствующие действия из описания каждого персонажа, проверяет равенство остальных строк и пересчитывает прирост.

```sh
PYTHONPATH=standalone/retail-formulas python3 - <<'PY'
from pathlib import Path
from statistics import mean
import measure_fury_cooldowns as before
import measure_fury_abandon as after
import verify_fury_cooldowns as cd
import verify_fury_abandon as ra

root = Path("docs/gildra-engine/fury-rotation")
_, old = before.audit(root / "cooldowns")
_, new = after.audit(root / "abandon")
assert len(new) == 12 and new.keys() == {key for key in old if key[3] == 1}
errors = []
for key, row in new.items():
    hp, profile, branch, reck, avatar = key
    original = cd.actor(profile, branch, cd.Control(hp, reck, avatar))
    actor = ra.actor(profile, branch, ra.Control(hp, reck, avatar))
    assert actor.count("/119139:1") == 1 and "/119139:1\n" in actor
    lines = actor.replace("/119139:1", "").splitlines()
    rules = [s for s in lines if s.split(",")[0] in ("actions+=/bloodbath", "actions+=/crushing_blow")]
    assert len(rules) == (2 if branch == "slayer" else 4)
    assert [s for s in lines if s not in rules] == original.splitlines()
    rust, simc = [100 * (row[k] / old[key][k] - 1) for k in ("dps", "simc_dps")]
    errors.append(abs(rust - simc))
    print(key, f"Rust {rust:+.4f}% SimC {simc:+.4f}% Δ {rust-simc:+.4f} п.п.")
print(f"Средняя абсолютная ошибка {mean(errors):.4f} п.п., максимум {max(errors):.4f} п.п.")
PY
```

Для нового замера на Linux нужен закреплённый двоичный файл M70 и новый каталог результатов.

```sh
cd standalone/retail-formulas
cargo build --offline --locked --release --example fury_rotation
binary="${CARGO_TARGET_DIR:-target}/release/examples/fury_rotation"
python3 measure_fury_abandon.py "$binary" /tmp/fury-abandon --simc ../../../m70/simc/engine/simc
python3 measure_fury_abandon.py --check /tmp/fury-abandon
```
