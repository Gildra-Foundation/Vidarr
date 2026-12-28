# Четыре ранга Rampaging Berserker

**16 прогнозов дали среднюю абсолютную ошибку DPS 0,54944%, максимум 1,26835%.** Ошибка прироста от таланта в среднем равна 0,18931 процентного пункта, максимум 0,55153. Сравнение каждого ранга идёт с [Reckless Abandon без Rampaging Berserker](../abandon/README.md) на том же профиле и при том же здоровье цели. Все четыре группы по четыре ранга упорядочены так же, как в SimC. Подбор экипировки здесь не проверялся.

| Здоровье цели | Пар | Средняя ошибка DPS | Максимум | Средняя ошибка прироста, п.п. | Максимум, п.п. |
|---|---:|---:|---:|---:|---:|
| [100%](berserker-100.csv) | 8 | 0,26601% | 0,48998% | 0,12309 | 0,25749 |
| [15%](berserker-15.csv) | 8 | 0,83286% | 1,26835% | 0,25553 | 0,55153 |

Два профиля уровня 90 без эффектов предметов, одна цель уровня 93 с бронёй 1470. Взяты исходные характеристики и оружие из [контролей low и high](../../../../standalone/retail-formulas/verify_fury_rotation.py). В списке Slayer включены Recklessness и Reckless Abandon. Героические таланты, Sudden Death, Anger Management и Bladestorm в этой серии отсутствуют. Сетка ярости с шагом 5, синхронные руки, один интервал фазы оружия. Фазы здоровья решены раздельно. Два прогноза записаны до [проверки](berserker-reference.csv) в SimC M70 `18428cd` Live `12.1.0.69587`, один поток, seed 301901, 300 измерений по 1260 с на вариант после прогрева. Точность полного билда пока неизвестна.

## Условные формулы

[Три записи узла 110412](../../../../standalone/retail-formulas/fury/cooldowns.rs) допускаются последовательно. У 137003 две точки. При активном Recklessness с рангом этой записи `k` стоимость Rampage равна `80 − 15k`. Множитель урона `1 + 0,05k` проверяется для каждого из четырёх ударов по времени попадания. При выходе за правую границу Recklessness следующий удар теряет бонус. Возврат Frothing Berserker в среднем равен `0,20 × 0,10 × фактическая стоимость`. В отчёте расход ярости проверяется через число применений под Recklessness. У SimC при 15% разделение затрат на Execute и Rampage ограничено доступными счётчиками с прогревом. [Проверка](../../../../standalone/retail-formulas/verify_fury_berserker.py) хранит допустимые границы. У первого ранга нельзя вывести число применений под Recklessness из цены.

137004 добавляет 10% к Rampage. Через 1 мс после первого удара выдаётся один стак Berserk. Каждая выдача действует 8 с независимо, давая по 3% силы на стак. 137002 продлевает Recklessness с 12 до 18 с и даёт три стака сразу. Общий внутренний кулдаун 500 мс блокирует +1 при одновременном Rampage. В M70 эти механики описаны в `sc_warrior.cpp` (строки 5529, 5755–5798, 7163–7175, 8486) и `buff.cpp` (строки 801–825). При достижимом переполнении лимита 10 стаков расчёт отклоняется.

[Распределение сроков](../../../../standalone/retail-formulas/fury/rotation/windows/berserker.rs) связано с яростью, активной способностью, фазой оружия, Enrage и остающимся временем кровотечения. При каждом значении числа стаков формулы заново применяют округление силы и силы атаки. Автоатаки интегрируются по интервалам постоянных множителей. Для Bloodbath учитывается сила на момент тика. Расчёт проверяет равенство среднего числа стаков и восьмикратной частоты их успешной выдачи. Число боёв в Rust равно нулю.

## Скорость и память

| Расчёт для тех же 16 вариантов | Время | Пиковый RSS, КиБ |
|---|---:|---:|
| [Исходный Rust](measurements.csv), `0baa2919` | 34,084 с | 46 040 |
| [Повтор Rust](reuse/measurements.csv), `9eb2a69b` | 12,205 с | 47 360 |
| [Отдельный SimC](measurements.csv) | 47,504 с | 135 712 |

При вычислении граничной меры [решатель](../../../../standalone/retail-formulas/markov/cycle/observed.rs) хранит полный набор сроков только на последнем участке, откуда выдачи могут перейти через границу 90-секундного кулдауна. Затем применяет полное произведение и проверяет невязку совместного распределения с допуском 10⁻¹⁰. При совпадении условий урона формула рассчитывается один раз, переходы каждого состояния сохраняются. Оба файла прогнозов совпали побайтово с исходными, контрольные суммы записаны в таблицах замеров. Ускорение вычислений Rust составило 2,79 раза, отношение времени SimC к повтору Rust составило 3,89. Это отдельные процессы на общем сервере без очистки системного файлового кеша. Сборка и предыдущая серия без таланта исключены. На сервере параллельно выполнялись другие проверки.

## Почему расходится добивание

В восьми случаях при 15% здоровья прогноз завышает частоту Rampage в среднем на 4,185 применения за 1000 с. Среднее отклонение урона Rampage составляет +141,17 DPS, Execute −39,88 DPS. При разбиении фазы синхронных рук на [два интервала](precision/berserker-15.csv) часть зависимости очередного попадания от текущей ярости сохраняется. База для изменения DPS тоже взята [при двух интервалах](../abandon/precision/abandon-5.csv). Оба расчёта проверены по тем же восьми внешним измерениям.

| Интервалов | Средняя ошибка DPS | Ошибка прироста, п.п. | Ошибка Rampage за 1000 с | Ошибка числа стаков | Время | RSS, КиБ |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 0,83286% | 0,25553 | 4,185 | 0,03336 | 7,755 с | 47 360 |
| 2 | 0,40269% | 0,11124 | 1,968 | 0,01562 | [13,407 с](precision/measurements.csv) | 44 072 |

[Повтор SimC](repeat/execute.csv) с seed 301902, по 1800 измерений после прогрева, занял 113,572 с на три варианта и две базы. Выбраны случаи с наибольшей ошибкой в каждой сетке и четвёртый ранг для второго профиля. Знак в таблице соответствует прогнозу минус повтор SimC.

| Профиль и ранг | Прирост SimC | Один интервал, п.п. | Два интервала, п.п. |
|---|---:|---:|---:|
| low 4 | +11,2371% | −0,3668 | +0,1156 |
| high 2 | +2,5486% | +0,0003 | +0,0263 |
| high 4 | +11,2025% | −0,3088 | +0,1596 |

На четвёртом ранге уменьшение ошибки подтверждается на обоих профилях. Для high 2 повтор изменил вывод о величине отклонения. Сравнение чувствительности выполнено после исходной сверки. Параметры основной серии сохранены.

## Воспроизведение

Офлайн-проверка из `standalone/retail-formulas` сверяет прогнозы, суммы урона, баланс ярости, файлы замеров, профили повторных измерений и их базовые значения.

```sh
out=../../docs/gildra-engine/fury-rotation/berserker
python3 -B measure_fury_berserker.py --check "$out"
python3 -B check_fury_berserker_precision.py "$out"
python3 -B - "$out" <<'PY'
import csv, sys
from pathlib import Path
from statistics import mean
import measure_fury_berserker as m

out=Path(sys.argv[1])
_,cases=m.audit(out)
for hp in (100,15):
    errors=[abs(row["error_pct"]) for key,row in cases.items() if key[0]==hp]
    gain=[abs(a-b) for h,_,_,a,b in m.gains(cases) if h==hp]
    print(hp,mean(errors),max(errors),mean(gain),max(gain))
with (out/"repeat"/"execute.csv").open() as f:
    rows={(r["profile"],int(r["rank"])):r for r in csv.DictReader(f)}
for (profile,rank),row in rows.items():
    if rank:
        old=rows[profile,0]
        a,b,c=(100*(float(row[k])/float(old[k])-1) for k in ("dps","dps_two","simc_dps"))
        print(profile,rank,a,b,c,a-c,b-c)
print("elapsed",sum(float(r["elapsed_s"]) for r in rows.values()))
PY
```

<details>
<summary>Повторные замеры на Linux с установленным SimC M70</summary>

Для исходного времени нужна сборка `0baa2919`, для оптимизированного расчёта подходит текущая версия. Основной замер сохраняет два прогноза до первого обращения к SimC. Дополнительные запуски читают архивные прогнозы только при проверке совпадения и при формировании внешнего отчёта.

```sh
set -e
work=$(mktemp -d)
simc=$(realpath ../../../m70/simc/engine/simc)
cargo build --offline --locked --release --example fury_rotation --target-dir "$work/target"
bin="$work/target/release/examples/fury_rotation"
python3 -B measure_fury_berserker.py "$bin" "$work/study" --simc "$simc"
python3 -B - "$bin" "$work/study" <<'PY'
import sys
from pathlib import Path
import measure_fury_cooldowns as study
import measure_fury_berserker as verify
binary=Path(sys.argv[1]).resolve()
out=Path(sys.argv[2])
for name, phases, extra in [("reuse",[100,15],[]),("precision",[15],["--bins=2"])]:
    folder=out/name
    folder.mkdir()
    runs=[]
    for health in phases:
        phase=["--execute"] if health==15 else []
        fn=verify.SERIES.files[health]
        r=study.measure([binary, "5", "--berserker", *phase, *extra], folder/fn)
        if name=="reuse":
            assert (out/fn).read_bytes()==(folder/fn).read_bytes()
            (folder/fn).unlink()
        runs.append(r)
        print(r,flush=True)
    with (folder/study.MANIFEST).open("x",newline="") as stream:
        study.write(stream,runs)
PY
python3 -B - ../../docs/gildra-engine/fury-rotation "$simc" > "$work/execute.csv" <<'PY'
import csv, sys
from pathlib import Path
from hashlib import sha256
from time import perf_counter
import verify_fury_rotation as base
import verify_fury_cooldowns as cd
import measure_fury_abandon as old
import measure_fury_berserker as new
import check_fury_berserker_precision as check

root, simc = Path(sys.argv[1]), Path(sys.argv[2]).resolve()
base.verify_binary(simc)
sources = {}
for m, name, filename in [(old, "abandon", "abandon-5.csv"), (new, "berserker", "berserker-15.csv")]:
    _, ref = m.audit(root / name)
    sources[m] = ref, check.two_bins(root/name/"precision",m.SERIES,filename,ref)
cd.ITERATIONS, base.SEED = 1800, 301902
writer = csv.writer(sys.stdout, lineterminator="\n")
writer.writerow(("profile","rank","actor_sha256","seed","n","seconds","dps","dps_two","simc_dps","simc_se","elapsed_s"))
for profile, rank in [("low",0),("low",4),("high",0),("high",2),("high",4)]:
    m = old if rank == 0 else new
    flags = (1,0) if rank == 0 else (1,0,rank)
    key = (15,profile,"slayer",*flags)
    c = m.verify.Control(15,*flags)
    actor = m.verify.actor(profile,"slayer",c)
    dps, two = [rows[key]["dps"] for rows in sources[m]]
    start = perf_counter()
    report = base.native(simc,actor,cd.ITERATIONS,cd.SECONDS)
    elapsed = perf_counter()-start
    v = m.verify.reference(report,profile,"slayer",c)
    m.SERIES.check(v,"slayer",c,"repeat",True)
    writer.writerow((profile,rank,sha256(actor.encode()).hexdigest(),base.SEED,cd.ITERATIONS,
                     cd.SECONDS,dps,two,v["simc_dps"],v["simc_se"],round(elapsed,6)))
    sys.stdout.flush()
PY
```
</details>
