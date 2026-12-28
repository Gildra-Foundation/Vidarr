# Повторное использование переходов перед окончанием бафа

Для одного состояния сравниваем длительность перехода с остатком бафа. Если решение и все его последствия завершаются строго раньше, перед окончанием бафа можно использовать ту же строку матрицы, что и в начале окна. При совпадении с границей строку рассчитываем отдельно. Первое решение после получения ярости от Reckless Abandon тоже считается отдельно. Число связей в CSV по-прежнему описывает логический граф.

[Замер](measurements.csv) выполнен в четырёх отдельных процессах Rust. Внутри каждого процесса шесть прогнозов, шаг ярости 5 и один интервал оружия. Сборка и запуск SimC в замер не входят. Первой для 100% здоровья запущена старая версия, для 15% новая. По одному замеру на сочетание версии и фазы, поэтому разница времени ориентировочная.

| Версия | 100%, с | 15%, с | Сумма, с | Максимум RSS, КиБ |
|---|---:|---:|---:|---:|
| 70ad7b40 | 4,617 | 7,858 | 12,475 | 44 280 |
| bd58df1a | 4,182 | 7,384 | 11,566 | 36 356 |

Пик памяти уменьшился на 17,9%. Все четыре вывода совпали побайтово с соответствующим [первым](../abandon-100.csv) или [вторым](../abandon-15.csv) прогнозом. Сохранены только время, пик RSS и хеш каждого файла.

## Воспроизведение

Для каждого из указанных коммитов собрать пример командой `cargo build --offline --locked --release --example fury_rotation` из `standalone/retail-formulas` в отдельном каталоге сборки. Из этого же каталога исходников на версии с отчётом выполнить команду, подставив пути к исполняемым файлам.

```sh
python3 -B - /path/to/old/fury_rotation /path/to/new/fury_rotation <<'PY'
import csv, hashlib, sys
from pathlib import Path
from tempfile import TemporaryDirectory
from measure_fury_rotation import measure
root = Path("../../docs/gildra-engine/fury-rotation/abandon")
binaries = dict(zip(("old", "new"), map(Path, sys.argv[1:]), strict=True))
with (root / "sharing/measurements.csv").open() as stream:
    runs = list(csv.DictReader(stream))
assert [r["file"] for r in runs] == ["old-100.csv", "new-100.csv", "new-15.csv", "old-15.csv"]
with TemporaryDirectory() as work:
    for r in runs:
        name, hp = Path(r["file"]).stem.split("-")
        expected = (root / f"abandon-{hp}.csv").read_bytes()
        assert hashlib.sha256(expected).hexdigest() == r["sha256"]
        args = [binaries[name].resolve(), "5", "--abandon"]
        if hp == "15":
            args.append("--execute")
        dest = Path(work) / r["file"]
        print(measure(args, dest))
        assert dest.read_bytes() == expected
PY
```
