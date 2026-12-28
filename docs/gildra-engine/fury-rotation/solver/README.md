# Повторный замер решателя Fury

Два набора по четыре случая на шагах ярости 5 и 1. В каждой из 16 строк совпали все поля, включая размер графа, невязку баланса, частоты действий, стоимость Execute и DPS. Контрольные суммы [новых замеров](measurements.csv) совпадают с опубликованными прогнозами для [Sudden Death](../sudden-death/measurements.csv) и [героических эффектов при 15% здоровья](../heroes-execute/measurements.csv).

| Серия из четырёх случаев | Шаг | Было, с | Стало, с | Было, КиБ | Стало, КиБ | Внешняя проверка, с |
|---|---:|---:|---:|---:|---:|---:|
| Sudden Death | 5 | 5,748 | 4,733 | 168 132 | 116 144 | 11,365 |
| Sudden Death | 1 | 25,940 | 19,639 | 742 096 | 511 100 | 11,365 |
| Героические эффекты и Execute | 5 | 1,008 | 0,544 | 17 128 | 17 776 | 11,599 |
| Героические эффекты и Execute | 1 | 5,076 | 2,697 | 48 384 | 42 652 | 11,599 |

В ревизии `084dcb7` [поиск состояний](../../../../standalone/retail-formulas/markov/rates.rs) использует хеш с фиксированными ключами. При совпадении хеша сравниваются все поля. Номера состояний присваиваются в порядке обнаружения. Одинаковые векторы средних наград и времени хранятся один раз, если есть место в индексе на 16 384 записи. Учитывается каждое состояние, даже при исчерпании индекса. В серии Sudden Death исходная версия уже собирала [матрицу переходов](../../../../standalone/retail-formulas/markov/iterative.rs) напрямую из строк. В серии с героическими эффектами в разницу скоростей также входят оптимизации [совместного распределения](../../../../standalone/retail-formulas/markov/conditional.rs) и [подсчёта стаков в окне](../../../../standalone/retail-formulas/markov/window.rs).

На шаге 1 Sudden Death всё ещё занимает в 1,73 раза больше времени, чем внешний эталон. На шаге 5 в серии с героическими талантами пик памяти немного вырос. Время внешней проверки взято из первичных серий. SimC повторно не запускали. Измеряли один новый процесс Rust на четыре случая подряд под Linux, системный файловый кэш не очищали. Это единичные замеры без оценки разброса. Они не показывают скорость полного подбора.

## Воспроизведение

Из корня репозитория на Linux. Скрипт измеряет только прогнозы Rust и после завершения всех четырёх процессов сравнивает их с сохранёнными файлами.

```sh
cd standalone/retail-formulas
cargo build --offline --locked --release --example fury_rotation
python3 -B - "${CARGO_TARGET_DIR:-target}/release/examples/fury_rotation" <<'PY'
import csv, sys
from pathlib import Path
from tempfile import TemporaryDirectory
from measure_fury_rotation import measure

binary = Path(sys.argv[1]).resolve()
root = Path("../../docs/gildra-engine/fury-rotation")
series = (("sudden", "sudden-death", ["--sudden"]),
          ("heroes-execute", "heroes-execute", ["--heroes", "--execute"]))
with TemporaryDirectory() as work:
    reports = []
    for label, folder, args in series:
        for grid in ("5", "1"):
            name = f"{label}-{grid}.csv"
            new = Path(work) / name
            result = measure([binary, grid, *args], new)
            reports.append((new, root / folder / name, result))
    with (root / "solver/measurements.csv").open() as stream:
        for (new, old, result), saved in zip(reports, csv.DictReader(stream), strict=True):
            if new.read_bytes() != old.read_bytes() or result["sha256"] != saved["sha256"]:
                raise ValueError(f"{new.name} changed")
            print(new.name, result["seconds"], result["max_rss_kib"])
PY
```
