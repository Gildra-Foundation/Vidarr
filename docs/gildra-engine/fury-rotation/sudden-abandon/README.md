# Sudden Death во время Recklessness и Reckless Abandon

По четырём вариантам средняя абсолютная ошибка DPS составила **0,46779%**, максимум **0,69727%**. При сравнении с теми же билдами без Sudden Death средняя абсолютная ошибка изменения DPS равна **0,16104 п.п.**. В одном случае расхождение по приросту достигло **0,55044 п.п.** Повтор с большей выборкой подтвердил проблему.

## Границы проверки

Используется список приоритетов Slayer без героических талантов, Bladestorm, Avatar, Anger Management и Improved Execute. Два фиксированных набора характеристик уровня 90 без эффектов предметов, одна цель уровня 93 с бронёй 1470. Шаг ярости 5, синхронные руки, одна группа фазы оружия. В [основной фазе](sudden-abandon-100.csv) Execute требует Sudden Death, при [15% здоровья](sudden-abandon-15.csv) доступен и без прока. Обе фазы рассчитаны отдельно.

При активации Recklessness до выбора способности добавляется 50 ярости. [Совместное распределение](../../../../standalone/retail-formulas/fury/rotation/windows.rs) сохраняет заряды, время последней попытки и внутренний кулдаун [Sudden Death](../../../../standalone/retail-formulas/fury/sudden_death.rs) при замене атак и возврате обычных способностей. В списке Slayer строка 52 поднимает Execute при одновременных Recklessness и Sudden Death выше Crushing Blow и Bloodbath. При достаточном запасе ярости раньше может пройти Rampage. Взятие и списание заряда самим Execute входят в один переход. Длинные интервалы между проками аппроксимированы геометрическим распределением. Для длинного интервала сохраняется условное среднее при регулярных попытках.

Оба прогноза записаны до [проверки](sudden-abandon-reference.csv) в SimC M70 `18428cd` Live `12.1.0.69587`, один поток, seed 301901, 300 итераций по 1260 с на вариант. [Внешняя проверка](../../../../standalone/retail-formulas/verify_fury_sudden_abandon.py) использует строки Execute и на 100% здоровья. Расход стаков в фазе добивания нельзя вывести из общего числа Execute. Для сравнения прироста взят [сохранённый контроль](../abandon/README.md) с тем же профилем, фазой, шагом и кулдаунами без 112301. Изменение считается относительно него отдельно для Rust и SimC.

| Здоровье | Профиль | DPS с 112301, Rust | SimC | Изменение Rust | Изменение SimC | Разность, п.п. |
|---|---|---:|---:|---:|---:|---:|
| 100% | low | 14 413,20 | 14 357,04 | −1,2206% | −1,1912% | −0,0294 |
| 100% | high | 23 811,64 | 23 758,25 | −1,2877% | −1,2628% | −0,0248 |
| 15% | low | 13 218,40 | 13 145,04 | +0,2669% | +0,8174% | −0,5504 |
| 15% | high | 21 801,41 | 21 650,45 | +0,2452% | +0,2846% | −0,0394 |

[Два запуска Rust](measurements.csv) заняли 55,987 с, пиковый RSS 201 368 КиБ. Внешняя проверка четырёх вариантов заняла 16,938 с при пике 135 276 КиБ. Rust медленнее в 3,31 раза. Это новые процессы на общем сервере без очистки системного файлового кеша. Сборка, сравнение с предыдущей серией и дополнительные эксперименты не входят во время. Параллельно шли другие проверки.

## Разбор отклонения в фазе добивания

Для low в [повторе](repeat/low-15.csv) при seed 301902 и 1800 итерациях на вариант SimC дал +0,6148%. При неизменном прогнозе Rust +0,2669% разность составила −0,3479 п.п. Время внешней проверки 41,119 с. Одного увеличения выборки недостаточно.

Модель занижает стоимость Execute и завышает частоту Rampage. У low с 112301 тратится в среднем 34,84 ярости за Execute против 35,78 в первой проверке SimC. Получается 1,095 Rampage в минуту против 0,915. Без 112301 разница в расходе ещё больше, 36,07 против 37,35. Сдвиг присутствует в обоих вариантах.

После основной сверки выполнен расчёт с двумя группами фазы оружия [без 112301](phase/plain.csv) и [с ним](phase/sudden.csv). Так частично сохраняется связь следующей автоатаки с запасом ярости. Для low с 112301 расход на Execute стал 35,31, частота Rampage 0,968 в минуту. Прирост +0,4450% ближе к первому измерению и к повтору, ошибки −0,3724 и −0,1698 п.п. Для high прирост +0,3899% вместо +0,2452% отдалился от исходной проверки +0,2846%. Число состояний с 112301 выросло с 138 446 до 235 316 у low и со 154 636 до 261 987 у high. Это проверка чувствительности после сравнения. Основные показатели выше оставлены без изменения.

## Воспроизведение

Из каталога `standalone/retail-formulas` можно проверить записи, сопоставить пары и проверить выборочные замеры.

```sh
out=../../docs/gildra-engine/fury-rotation/sudden-abandon
python3 -B measure_fury_sudden_abandon.py --check "$out"
python3 -B - "$out" <<'PY'
import csv, sys
from pathlib import Path
from statistics import mean
import measure_fury_abandon as old
import measure_fury_sudden_abandon as new

out = Path(sys.argv[1])
_, before = old.audit(out.parent / "abandon")
_, after = new.audit(out)
errors = []
def gains(a, b):
    return [100 * (float(b[k]) / float(a[k]) - 1) for k in ("dps","simc_dps")]
for key, row in after.items():
    pred, ref = gains(before[key], row)
    errors.append(abs(pred-ref))
    print(key, pred, ref, pred-ref)
print(mean(errors), max(errors))

def read(path):
    with path.open() as stream:
        return list(csv.DictReader(stream))
repeat = read(out/"repeat"/"low-15.csv")
for i, path in enumerate([out.parent/"abandon", out]):
    source, = [r for r in read(path/(path.name+"-reference.csv"))
               if (r["health_pct"],r["profile"],r["branch"]) == ("15","low","slayer")]
    r = repeat[i]
    assert all(r[k]==source[k] for k in ("actor_sha256","dps","seconds"))
    assert (r["sudden_death"],r["seed"],r["n"])==(str(i),"301902","1800")
    assert abs(float(r["error_pct"])-100*(float(r["dps"])/float(r["simc_dps"])-1))<1e-10
pred, ref = gains(*repeat)
print("repeat",pred,ref,pred-ref)

pairs = [read(out/"phase"/f"{name}.csv") for name in ("plain","sudden")]
assert len(pairs[0])==len(pairs[1])==2
for profile,(a,b) in zip(("low","high"),zip(*pairs),strict=True):
    for series,row in zip((old.SERIES,new.SERIES),(a,b)):
        assert set(row)==series.prediction_fields(15)|{"weapon_bins"}
        assert [row[k] for k in ("profile","branch","grid","weapon_bins","heroes","execute_phase","recklessness","avatar")]==[profile,"slayer","Five","2","0","1","1","0"]
        values = {k:float(v) for k,v in row.items() if k not in ("profile","branch","grid")}
        series.check(values,"slayer",series.adapter.Control(15,1,0),profile)
    print(profile, 100*(float(b["dps"])/float(a["dps"])-1))
PY
cargo test --locked --offline --release --test fury_rotation sudden_death_crosses
```

Новая серия на Linux с тем же SimC и отдельный повтор low. Для повтора скрипт использует уже проверенные прогнозы двух серий из репозитория.

```sh
set -eu
work=$(mktemp -d)
simc=../../../m70/simc/engine/simc
cargo build --offline --locked --release --example fury_rotation --target-dir "$work/target"
bin="$work/target/release/examples/fury_rotation"
python3 -B measure_fury_sudden_abandon.py "$bin" "$work/sudden-abandon" --simc "$simc"
"$bin" 5 --abandon --slayer-only --execute --bins=2 > "$work/plain.csv"
"$bin" 5 --abandon --slayer-only --execute --bins=2 --sudden > "$work/sudden.csv"
python3 -B - ../../docs/gildra-engine/fury-rotation "$simc" > "$work/low-15.csv" <<'PY'
import csv, sys
from pathlib import Path
from hashlib import sha256
from time import perf_counter
import verify_fury_rotation as base
import verify_fury_cooldowns as cd
import measure_fury_abandon as old
import measure_fury_sudden_abandon as new

root, simc = Path(sys.argv[1]), Path(sys.argv[2]).resolve()
base.verify_binary(simc)
key = (15, "low", "slayer", 1, 0)
pair = [(m, m.audit(root / path)[1][key]) for m, path in
        [(old, "abandon"), (new, "sudden-abandon")]]
cd.ITERATIONS, base.SEED = 1800, 301902
writer = csv.writer(sys.stdout, lineterminator="\n")
writer.writerow(("sudden_death","actor_sha256","seed","n","seconds","dps","simc_dps","simc_se","error_pct","elapsed_s"))
for enabled, (m, row) in enumerate(pair):
    c = m.verify.Control(15, 1, 0)
    actor = m.verify.actor("low", "slayer", c)
    start = perf_counter()
    report = base.native(simc, actor, cd.ITERATIONS, cd.SECONDS)
    elapsed = perf_counter() - start
    v = m.verify.reference(report, "low", "slayer", c)
    m.SERIES.check(v,"slayer",c,"repeat",True)
    dps, ref = row["dps"], v["simc_dps"]
    writer.writerow((enabled,sha256(actor.encode()).hexdigest(),base.SEED,cd.ITERATIONS,
                     cd.SECONDS,dps,ref,v["simc_se"],100*(dps/ref-1),round(elapsed,6)))
    sys.stdout.flush()
PY
```
