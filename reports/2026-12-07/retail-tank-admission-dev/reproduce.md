# Повторение прогонов Retail

Распаковать архив и [контрольные измерения](../retail-tank-roster-dev/report.md). Из корня репозитория запустить команды, задав пути к обоим каталогам.

```bash
set -eu
groups=(pair)
if test -f "$OUT/four.json"; then groups+=(four); fi
python3 scripts/gear_tank_queue.py "$OUT" "$REF" "${groups[@]}" --admission
python3 scripts/verify_tank_queue_mutations.py "$OUT" "$REF" "${groups[@]}" --admission
```

Первый прерванный прогон версии a4722d640 и повтор версии 7f24b8de8 сохранены отдельно. Они в успешную серию не входят. Для пересчёта используются реальные серверные функции из 1649518e8 и сценарий измерений cad71b24d для пары либо 07748e080 для группы из четырёх. Нужны контейнеры DEV и сохранённые снимки role268.json, role581.json и остальных четырёх специализаций в INPUTS. В CONTROLS требуется исходный файл all581-input.json контрольного прогона. Снимки, личные данные и токены не входят в архив.

```bash
export ROTATION_WORKER_URL="http://$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' wowarcana-dev-simulation-1):8080"
export API_INTERNAL_URL="http://$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' wowarcana-dev-api-1):8080"
cd apps/web
args=(--experimental-transform-types --no-warnings --import ./tests/auction/resolve.mjs)
node "${args[@]}" scripts/test-farm-queue.mjs
node "${args[@]}" scripts/test-farm-tank.mjs
for group in pair four; do
  node "${args[@]}" scripts/verify-tank-queue.mjs "$INPUTS" "$FRESH/$group" "$group" "$CONTROLS"
done
```

Передать настройки Blizzard через изолированное окружение разработки. В фактическом прогоне использован токен приложения, полученный в контейнере DEV и переданный через память. Проверка повторных предметов для охотника на демонов сравнивает подготовленное снаряжение с независимым снимком. Для рыцаря смерти она сверяет оба подготовленных варианта в памяти до начала расчёта. Время подготовки исходного профиля Battle.net в эти измерения не входит.
