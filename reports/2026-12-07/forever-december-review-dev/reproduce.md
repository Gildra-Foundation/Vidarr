# Как повторить проверку

Выполнять из корня репозитория в тестовом окружении. OUT указывает на пустой каталог для записи, DB на базу версии dev, SRC на репозиторий WoWSims с обеими ревизиями из changes.json. CANDIDATE указывает на db.json из второй ревизии. Нужны Go и инструменты сборки protobuf проекта, Python, зависимости веб-приложения и Playwright. NATIVE указывает на комплект ForeverSims для текущего dev. Команды сборки создают отдельные каталоги вне рабочего сервиса.

~~~bash
set -eu
s=scripts/forever-auction
export PYTHONPATH="$PWD/scripts:$PWD/$s"
mkdir -p "$OUT"
sh "$s/reference/build.sh" "$SRC" "$OUT/base" --effect-control
sh "$s/reference/build-comparison.sh" "$SRC" "$OUT/new"
sh "$s/reference/build-comparison.sh" "$SRC" "$OUT/off" --disabled
for mode in release comparison disabled; do
  dir=new
  if [ "$mode" = disabled ]; then dir=off; fi
  python3 "$s/verify_december_effects.py" --database "$DB" --candidate "$CANDIDATE" \
    --release "$OUT/base" --comparison "$OUT/$dir" --part "$mode" --report "$OUT/$mode.json"
done
python3 - "$OUT" <<'PY'
import json,sys
from pathlib import Path
from verify_december_effects import validate
validate(*(json.loads((Path(sys.argv[1])/(k+'.json')).read_bytes())
           for k in ('release','comparison','disabled')))
PY
~~~

Для сверки подземелья нужна страница [NeverFF](https://www.neverff.com/wow-forever/dungeons/shapers-terrace) той же версии. Её контрольная сумма записана в terrace-sources.json. При обновлении страницы нужно пересмотреть расхождения. Содержимое исходных HTML-страниц в архив не входит. В папке PAGES имена файлов соответствуют последнему сегменту адреса подземелья с расширением html, в ITEMS используются числовые идентификаторы из review.json.

~~~bash
python3 "$s/review_december_catalog.py" --database "$DB" --candidate "$CANDIDATE" \
  --page "$PAGES/shapers-terrace.html" --report "$OUT/changes.json"
python3 "$s/observed_rates.py" --pages "$PAGES"
python3 "$s/review_missing_rates.py" --database "$DB" --pages "$ITEMS" \
  --report "$OUT/review.json" --counts "$OUT/counts.json"
FOREVER_DATABASE="$DB" GEAR_REPORT_DIR="$OUT/regression" bash scripts/check-gear-editions.sh
python3 scripts/test_gear_acceptance.py
~~~

Первые три команды создают гостевые задания на dev. Для сравнения до и после скопировать папку before из архива в OUT. Для воспроизведения исторических расчётов скопировать и папку classes.

~~~bash
python3 scripts/verify-gear-terrace-dev.py "$OUT/after"
python3 scripts/verify-gear-raid-guard-dev.py "$OUT"
node apps/web/scripts/verify-gear-terrace-dev.mjs "$OUT/ui"
python3 "$s/verify_terrace_replay.py" --database "$DB" --reference "$OUT/base" \
  --native "$NATIVE" --folder "$OUT"
python3 "$s/verify_mixed_snapshot.py" --database "$DB" --reference "$OUT/base" --reports "$OUT/classes"
python3 "$s/verify_dev_winners.py" --database "$DB" --reference "$OUT/base" \
  --native "$NATIVE" --reports "$OUT/classes"
~~~

Для новой проверки девяти классов запустить verify_dev_gear.py с путём к новой папке classes. Срез аукциона должен совпадать по дому, региону и времени с заданием. Передать его через --source в verify_mixed_snapshot.py. Проверить целостность архива можно командой sha256sum -c SHA256SUMS в распакованном каталоге.
