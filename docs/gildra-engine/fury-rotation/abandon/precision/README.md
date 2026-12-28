# Reckless Abandon при 15% здоровья. Чувствительность к сетке

Из трёх вариантов **шаг ярости 5 и два интервала автоатак** дали наименьшую среднюю ошибку DPS, 0,2675%. Дополнительные точки у порогов ярости помогли точнее оценить частоту Rampage, но средняя ошибка DPS выросла до 0,4195%.

После [исходной проверки](../README.md) сравнили те же шесть случаев с [одним набором результатов SimC](../abandon-reference.csv). У low и high включены Recklessness и Reckless Abandon. Для списка Slayer взят один вариант, для Thane — варианты с Avatar и без него. Новых боёв не проводили.

| Сетка ярости | Интервалов оружия | Ошибка DPS | Ошибка Rampage за 1000 с | Ошибка потерь ярости при активации, ед./с | Время Rust | Пик RSS |
|---|---:|---:|---:|---:|---:|---:|
| [Шаг 5](../abandon-15.csv) | 1 | 0,3601% | 2,804 | 0,005704 | 8,020 с | 44 412 КиБ |
| [Шаг 5](abandon-5.csv) | 2 | 0,2675% | 1,495 | 0,003040 | 15,944 с | 80 156 КиБ |
| [С порогами](abandon-thresholds.csv) | 2 | 0,4195% | 0,679 | 0,003759 | 19,985 с | 88 912 КиБ |

Для каждого показателя приведена средняя абсолютная ошибка по шести случаям. Для потерь при активации Recklessness взято расстояние до диапазона SimC, внутри него ошибка равна нулю. Границы отражают неизвестную долю потерь в прогревочном бою. Разброс выборки они не учитывают. [Замеры](measurements.csv) относятся к одному запуску Rust на шесть расчётов для каждой настройки.

Два интервала сохраняют часть связи между запасом ярости и фазой синхронных рук. [Пороговая сетка](../../../../../standalone/retail-formulas/fury/rotation/projection.rs) дополнительно уточняет шаг 5 у значений 20, 40, 80 и 100. Так сохраняются текущая доступность способностей и ожидаемая цена Execute. После следующего начисления ярости выбор всё ещё может отличаться.

При двух интервалах переход к порогам снизил среднюю ошибку DPS Slayer с 0,331% до 0,159%, но повысил её у Thane с 0,236% до 0,550%. У low Thane без Avatar в исходном расчёте ошибки Rampage (+48,47 DPS) и Execute (−46,62 DPS) почти компенсировались. С двумя интервалами и порогами они составили +14,24 и −51,50 DPS. Суммарная ошибка всех источников выросла по модулю с 11,42 до 79,32 DPS.

<details>
<summary>Проверка без новых замеров</summary>

Ревизия `70ad7b40`. Для двух дополнительных расчётов использовались аргументы `5 --abandon --bins=2 --execute` и `thresholds --abandon --bins=2 --execute` примера `fury_rotation` в указанном порядке. Команда из корня репозитория сверяет SHA-256, состав пар, баланс и показатели по сохранённым CSV.

```sh
PYTHONPATH=standalone/retail-formulas python3 - <<'PY'
import csv, hashlib
from pathlib import Path
from statistics import mean
import measure_fury_abandon as a
import measure_fury_cooldowns as c

d = Path("docs/gildra-engine/fury-rotation/abandon/precision")
records, cases = a.audit(d.parent)
refs = {k: v for k, v in cases.items() if k[0] == 15}
assert len(refs) == 6

def show(table, run):
    assert table.keys() == refs.keys()
    errors = []
    for key, row in table.items():
        ref = refs[key]
        loss = row["activation_waste_per_s"]
        gap = max(0, ref["simc_activation_waste_lower_per_s"] - loss,
                  loss - ref["simc_activation_waste_upper_per_s"])
        errors.append((100 * abs(row["dps"] / ref["simc_dps"] - 1),
                       1000 * abs(row["rampage_per_s"] - ref["simc_rampage_per_s"]), gap))
    print(run["file"], *map(mean, zip(*errors)), run["seconds"], run["max_rss_kib"])

show(refs, next(r for r in records if r["file"] == "abandon-15.csv"))
with (d / "measurements.csv").open() as stream:
    runs = list(csv.DictReader(stream))
fields = c.schema(False, False, c.SOURCES) | c.EXTRA | a.EXTRA | {"weapon_bins"}
for (arg, grid), run in zip([("5", "Five"), ("thresholds", "Thresholds")], runs, strict=True):
    name = f"abandon-{arg}.csv"
    data = (d / name).read_bytes()
    assert run["file"] == name and hashlib.sha256(data).hexdigest() == run["sha256"]
    assert float(run["seconds"]) > 0 and int(run["max_rss_kib"]) > 0
    table = {}
    for row in c.rows(data, name, fields):
        c.base.check(row, grid=grid, weapon_bins="2", heroes="0", execute_phase="1", recklessness="1")
        key = 15, row["profile"], row["branch"], 1, int(row["avatar"])
        assert key in refs and key not in table
        vals = {k: c.number(v, name) for k, v in row.items() if k not in ("profile", "branch", "grid")}
        c.validate(vals, key[2], a.verify.Control(15, 1, key[4]), name, series=a.SERIES)
        table[key] = vals
    show(table, run)
PY
```

</details>
