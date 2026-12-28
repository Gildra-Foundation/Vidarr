# Burst of Power у Mountain Thane

На восьми проверках без эффектов предметов средняя абсолютная ошибка DPS составила **0,10288%**, максимум **0,34034%**. Для четырёх пар средняя абсолютная ошибка прироста от таланта равна **0,17291 п.п.**, максимум **0,34742 п.п.**. Расчёт двух фаз в Rust занял **8,759 с**, отдельная проверка в SimC **22,123 с**. Ускорение 2,53 раза относится к этой серии. Полный билд и рынок здесь не измерялись.

## Условия

В [основной фазе](power-100.csv) и при [15% здоровья](power-15.csv) только одна цель уровня 93 с бронёй 1470. Два фиксированных профиля уровня 90, синхронные руки, один интервал фазы оружия, шаг ярости 5. Взяты варианты [Thunder Blast с Flashing Skies](../blast/README.md), есть Gathering Clouds, Crashing Thunder, Improved Raging Blow и Wrath and Fury. В каждой паре меняется только 117404. Нет Avatar, Recklessness или усилений от предметов. Прогнозы зафиксированы до [внешней проверки](power-reference.csv). Условные частоты в Rust рассчитаны по формулам.

SimC M70 `18428cd` Live `12.1.0.69587`, один поток, seed 301901, 300 измерений по 1 260 с после прогрева на вариант. Прирост равен `100 × (DPS с талантом / DPS без таланта − 1)`. Разность дана со знаком Rust минус SimC. Для срабатываний и времени действия первое число получено в Rust, второе в SimC.

| Здоровье | Профиль | Прирост Rust | Прирост SimC | Разность, п.п. | Проков в минуту | Время с зарядами |
|---|---|---:|---:|---:|---:|---:|
| 100% | low | 7,9531% | 8,0503% | −0,0972 | 1,8797 / 1,8894 | 11,0153% / 10,9269% |
| 100% | high | 7,7465% | 7,7617% | −0,0152 | 1,9398 / 1,9187 | 11,0252% / 10,8395% |
| 15% | low | 7,9830% | 8,2148% | −0,2318 | 2,1140 / 2,0970 | 12,0282% / 11,8875% |
| 15% | high | 7,8241% | 7,4767% | +0,3474 | 2,1803 / 2,1654 | 12,0287% / 11,9005% |

[Журнал](measurements.csv) содержит время, пиковый RSS и SHA-256 каждого файла. Два отдельных процесса Rust заняли 3,937 и 4,821 с при пике 100 784 КиБ. Внешняя проверка потребовала 135 156 КиБ. Самая большая система состоит из 129 762 состояний и 1 233 671 связи. Невязка ниже 4 × 10⁻¹⁵.

## Повторная проверка фазы добивания

В обеих парах при 15% разность превысила 0,2 п.п. Стандартная ошибка оценок SimC в основной серии составляла 16,35–34,05 DPS. [Дополнительная выборка](repeat/execute-repeat.csv) использует 2 400 измерений на вариант и seed 301902. Прогнозы Rust и персонажи сохранены без изменений. Этот замер учитывается отдельно.

| Профиль | Прирост Rust | Повтор SimC | Разность, п.п. | Стандартная ошибка SimC без / с талантом, DPS |
|---|---:|---:|---:|---:|
| low | 7,9830% | 7,9739% | +0,0092 | 6,39 / 7,37 |
| high | 7,8241% | 7,8115% | +0,0126 | 10,43 / 12,06 |

Средняя абсолютная ошибка прироста на повторе составила 0,01087 п.п. При одном и том же прогнозе изменился сам эталон. По двум парам нельзя заключить, что ошибка всегда будет такой малой. Время повтора 88,251 с, оно не входит в сравнение основной серии.

## Механика

- [Статические данные](../../../../standalone/retail-formulas/fury/burst.rs) связывают 117404, 437118 и 437121. В `sc_warrior.cpp` 2383–2384 проверка вызывается при каждой Lightning Strike. При нулевой задержке ауры первый успех закрывает проверку на 100 мс. Вероятность получения двух зарядов для k одновременных молний равна `1 − (1 − 0,15)^k`. Для двух молний это 27,75%. Условие считается после определения числа молний в той же строке переходов.
- В строках 8529–8532 задаётся максимальное начальное число зарядов. Каждый успех добавляет два заряда с ограничением два и обновляет общие 15 с. В [совместном распределении](../../../../standalone/retail-formulas/fury/rotation/power.rs) учитываются переполнение, расход и истечение. Задержка получения 100 мс и ограничение расходования 250 мс короче GCD каждого подходящего действия. Промежутки между действиями не требуют отдельного счётчика для этих двух ограничений.
- В строках 1160–1162, 2599, 2694–2701, 2833 и 2936–2942 описаны усиление и расход. До расхода одного заряда прямой урон Bloodthirst или Bloodbath умножается на 1,35. У эффекта 1160121 установлен флаг `EX_SUPPRESS_STACKING` в M70 `sc_spell_data.inc` 69248. Флаг проверен вручную, в JSON он отсутствует. При обновлении сборки его нужно проверить снова. Кровотечение 113344 не усиливается. При расходовании даётся ещё 2 ярости до ограничения запаса, под Recklessness 3. После удара сбрасывается общий кулдаун. Получение заряда само по себе текущий кулдаун не сбрасывает.
- [Проверка прогноза](../../../../standalone/retail-formulas/measure_fury_power.py) восстанавливает частоту проков из `0,15 × молнии/с − 0,15² × 0,325 × Thunder Blast/с`. Двойное число проков должно равняться сумме расходов, превышений лимита и истекших зарядов. [Проверка SimC](../../../../standalone/retail-formulas/verify_fury_power.py) разделяет начала и обновления бафа, а также события переполнения и число потерянных зарядов. Статистика получения ярости включает прогрев. Для зачётной части в таблице приведены границы расхода и истечения с учётом возможных остатков в конце.
- [Отдельный тест](../../../../standalone/retail-formulas/tests/fury_rotation.rs) проверяет сброс при Reckless Abandon, общий баланс ярости и число тиков кровотечения. Комбинации с Avatar of the Storm, Storm Surge и Capacitance требуют отдельной проверки. Когда число молний меняет запас зарядов, нельзя переносить частоты из другой сборки.

## Воспроизведение

Из каталога `standalone/retail-formulas` для проверки сохранённых результатов

```sh
out=../../docs/gildra-engine/fury-rotation/power
python3 -B measure_fury_power.py --check "$out"
python3 -B - "$out" <<'PY'
import csv, sys
from pathlib import Path
out=Path(sys.argv[1])
original=[r for r in csv.DictReader((out/"power-reference.csv").open()) if r["health_pct"]=="15"]
repeat=list(csv.DictReader((out/"repeat/execute-repeat.csv").open()))
assert len(original)==len(repeat)==4
for a,b in zip(original,repeat):
    assert all(a[k]==b[k] for k in ("actor_sha256","profile","dps","seconds"))
    assert (b["power"],b["seed"],b["n"])==(a["burst_of_power"],"301902","2400")
    assert abs(float(b["error_pct"])-100*(float(b["dps"])/float(b["simc_dps"])-1))<1e-10
for a,b in zip(repeat[::2],repeat[1::2]):
    pred,ref=(100*(float(b[k])/float(a[k])-1) for k in ("dps","simc_dps"))
    print(a["profile"],pred,ref,pred-ref)
PY
cargo test --locked --offline --lib fury::burst
cargo test --locked --offline --lib fury::rotation::power
cargo test --locked --offline --release --test fury_rotation power_
```

Для нового замера нужен Linux и SimC M70 с проверяемой контрольной суммой.

```sh
set -eu
work=$(mktemp -d)
simc=../../../m70/simc/engine/simc
cargo build --offline --locked --release --example fury_rotation --target-dir "$work/target"
python3 -B measure_fury_power.py "$work/target/release/examples/fury_rotation" "$work/power" --simc "$simc"
python3 -B - "$work/power" "$simc" > "$work/execute-repeat.csv" <<'PY'
import csv, sys
from pathlib import Path
from hashlib import sha256
from time import perf_counter
import verify_fury_rotation as base
import verify_fury_power as power
from measure_fury_power import audit
_, cases = audit(Path(sys.argv[1]))
simc = Path(sys.argv[2]).resolve()
base.verify_binary(simc)
n, base.SEED = 2400, 301902
writer = csv.writer(sys.stdout, lineterminator="\n")
writer.writerow(("profile","power","actor_sha256","seed","n","seconds","dps","simc_dps","simc_se","error_pct","elapsed_s"))
for profile in base.PROFILES:
    for enabled in (0,1):
        row = cases[15,profile,"thane",enabled]
        c = power.Control(15,enabled)
        actor = power.actor(profile,"thane",c)
        start = perf_counter()
        report = base.native(simc,actor,n,power.SECONDS)
        elapsed = perf_counter()-start
        result = base.reference(report,profile,"thane",n,power.SECONDS,heroes=True,execute=True,control=c)
        dps, ref = row["dps"], result["simc_dps"]
        writer.writerow((profile,enabled,sha256(actor.encode()).hexdigest(),base.SEED,n,power.SECONDS,dps,ref,result["simc_se"],100*(dps/ref-1),round(elapsed,6)))
        sys.stdout.flush()
PY
```
