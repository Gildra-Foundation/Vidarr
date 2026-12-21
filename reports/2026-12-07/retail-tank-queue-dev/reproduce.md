# Повторная проверка очереди Retail

Архив содержит только измерения и общедоступные идентификаторы предметов. Для повторной проверки сохранённых результатов нужен распакованный архив retail-tank-roster-dev. Из корня репозитория запустить команды, задав пути к обоим каталогам. Вторую группу добавлять при наличии pair.json.

```bash
groups=(four)
if test -f "$OUT/pair.json"; then groups+=(pair); fi
python3 scripts/gear_tank_queue.py "$OUT" "$REF" "${groups[@]}"
python3 scripts/verify_tank_queue_mutations.py "$OUT" "$REF" "${groups[@]}"
```

Для нового запуска нужны отдельный пустой каталог, действующие контейнеры DEV и сохранённые снимки role250.json, role104.json, role66.json, role73.json, role268.json и role581.json с полями character и armory. Данные профилей и ключи приложения в отчёт не включены. В изолированной среде предоставить идентификатор и секрет приложения через окружение DEV для получения токена приложения Blizzard. Для фактического прогона токен был получен из контейнера DEV и передан серверному коду в памяти. Подтверждение входа пользовательского аккаунта не входит в эту проверку.

```bash
set -eu
umask 077
export ROTATION_WORKER_URL="http://$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' wowarcana-dev-simulation-1):8080"
export API_INTERNAL_URL="http://$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' wowarcana-dev-api-1):8080"
cd apps/web
args=(--experimental-transform-types --no-warnings --import ./tests/auction/resolve.mjs)
node "${args[@]}" --test tests/auction/{performance/reference-loading,reliability/market-locale}.test.mjs
node "${args[@]}" scripts/test-farm-tank-queue.mjs
node "${args[@]}" scripts/test-farm-tank.mjs
for group in four pair; do
  node "${args[@]}" scripts/verify-tank-queue.mjs "$INPUTS" "$FRESH/$group" "$group"
done
```

Запросы ограничены действующими контейнерами разработки. Порядок запуска, уровень ключа +10, героическая сложность рейда, все слоты и полный режим зафиксированы в сценарии. Измеряется время по серверным часам. Новые снимки, обновления источников или смена версии симулятора требуют собственной независимой сверки. Ошибки 429 и 503 не воспроизводятся намеренным превышением ограничений внешнего API.
