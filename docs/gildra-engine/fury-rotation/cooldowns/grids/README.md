# Slayer при 15% здоровья цели. Шаг ярости и фаза автоатак

На двух профилях при шаге ярости 1 и двух фазах оружия средняя абсолютная ошибка DPS составила **0,140%**. Шесть фаз снизили её до **0,138%** и увеличили время расчёта пары с 8,904 до 30,559 с. У high при этом ошибка по модулю выросла.

Это анализ чувствительности **после исходной проверки**. Во всех шести вариантах использованы те же [два результата SimC](../cooldowns-reference.csv) для списка Slayer с Recklessness, без Avatar, героических талантов и Sudden Death. Условия [основной серии](../README.md) сохранены. Для low эталон равен 12 373,09 DPS и 6,854 применения Rampage за 1000 с, для high — 20 428,17 DPS и 7,741 применения. Новых боёв не проводили.

В каждой паре значений первым идёт low, вторым high. Отклонение Rampage равно разности частот Rust и SimC за 1000 секунд, ошибка DPS равна `100 × (Rust / SimC − 1)`. [Время и пиковый RSS](measurements.csv) относятся к одному запуску Rust на оба профиля.

| Шаг ярости | Фаз | Δ Rampage за 1000 с | Ошибка DPS | Средняя по модулю | Время, с | RSS, КиБ |
|---:|---:|---:|---:|---:|---:|---:|
| [5](grid-5-1.csv) | 1 | +4,030 / +3,922 | +1,133% / +0,842% | 0,987% | 1,041 | 17 776 |
| [1](grid-1-1.csv) | 1 | +2,675 / +2,517 | +0,788% / +0,497% | 0,643% | 5,468 | 38 208 |
| [5](grid-5-2.csv) | 2 | +1,539 / +1,368 | +0,503% / +0,214% | 0,359% | 2,092 | 18 356 |
| [1](grid-1-2.csv) | 2 | +0,355 / +0,188 | +0,200% / −0,081% | 0,140% | 8,904 | 49 508 |
| [5](grid-5-6.csv) | 6 | +1,366 / +1,202 | +0,455% / +0,165% | 0,310% | 7,086 | 39 880 |
| [1](grid-1-6.csv) | 6 | +0,167 / +0,031 | +0,150% / −0,126% | 0,138% | 30,559 | 159 144 |

Разбиение периода синхронных рук сохраняет часть связи между запасом ярости и временем следующего удара. Переход с одной фазы на две при шаге 5 сократил избыток Rampage сильнее, чем уменьшение шага до 1 при одной фазе. При шаге 1 шесть фаз приблизили частоту Rampage к эталону на обоих профилях. Средняя абсолютная ошибка частоты снизилась с 0,272 до 0,099 применения за 1000 с по сравнению с двумя фазами.

Стандартная ошибка среднего DPS в SimC равна 12,09 у low и 19,21 у high. Разница прогнозов для двух и шести фаз при шаге 1 составляет соответственно 6,20 и 9,25 DPS. На этих данных преимущество шести фаз по общему DPS остаётся неопределённым.

## Проверка и воспроизведение

<details>
<summary>Проверить исходный отчёт, порядок файлов, SHA-256 и 12 строк без запуска модели и SimC</summary>

Из корня репозитория выполните команду ниже.

```sh
PYTHONPATH=standalone/retail-formulas python3 - <<'PY'
import csv, hashlib
from pathlib import Path
from statistics import mean
import measure_fury_cooldowns as m

d = Path("docs/gildra-engine/fury-rotation/cooldowns/grids")
_, refs = m.audit(d.parent)
with (d / "measurements.csv").open() as stream:
    runs = list(csv.DictReader(stream))
order = [(g, b) for b in (1, 2, 6) for g in (5, 1)]
for (g, b), run in zip(order, runs, strict=True):
    name = f"grid-{g}-{b}.csv"
    data = (d / name).read_bytes()
    assert run["file"] == name and hashlib.sha256(data).hexdigest() == run["sha256"]
    assert float(run["seconds"]) > 0 and int(run["max_rss_kib"]) > 0
    fields = m.schema(False, False, m.SOURCES) | m.EXTRA | ({"weapon_bins"} if b > 1 else set())
    errors = []
    for profile, row in zip(("low", "high"), m.rows(data, name, fields), strict=True):
        m.base.check(row, profile=profile, branch="slayer", heroes="0", execute_phase="1",
                     grid={5: "Five", 1: "One"}[g], recklessness="1", avatar="0")
        assert int(row.get("weapon_bins", 1)) == b
        r = {k: m.number(v, name) for k, v in row.items() if k not in ("profile", "branch", "grid")}
        m.validate(r, "slayer", m.cd.Control(15, 1, 0), name)
        ref = refs[15, profile, "slayer", 1, 0]
        delta = 1000 * (r["rampage_per_s"] - ref["simc_rampage_per_s"])
        error = 100 * (r["dps"] / ref["simc_dps"] - 1)
        errors.append(abs(error))
        print(name, profile, f"{delta:+.3f} {error:+.3f}%")
    print(f"MAE {mean(errors):.3f}%", run["seconds"], run["max_rss_kib"])
PY
```

</details>

<details>
<summary>Повторить замер Rust на Linux</summary>

Нужны ревизия `a516261` и новый каталог результатов. Команды выполняются из корня репозитория.

```sh
cd standalone/retail-formulas
cargo build --offline --locked --release --example fury_rotation
python3 - "${CARGO_TARGET_DIR:-target}/release/examples/fury_rotation" /tmp/fury-cd-grids <<'PY'
import sys
from pathlib import Path
from measure_fury_rotation import measure
from measure_fury_slayer import write
binary, folder = (Path(arg).resolve() for arg in sys.argv[1:])
folder.mkdir()
runs = []
for bins in (1, 2, 6):
    for grid in ("5", "1"):
        cmd = [binary, grid, "--slayer-only", "--cooldowns", "--execute", f"--bins={bins}"]
        runs.append(measure(cmd, folder / f"grid-{grid}-{bins}.csv"))
with (folder / "measurements.csv").open("x", newline="") as stream:
    write(stream, runs)
PY
```

</details>
