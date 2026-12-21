#!/usr/bin/env bash
# Attach a verified picker release to the development site. No published worker port.
set -euo pipefail
root=/opt/wowarcana-dev
rev=$(git rev-parse --verify "${1:?expected checked dev revision}^{commit}")
db=$(realpath "${2:?expected pinned WoWSims database JSON}")
image=${FOREVER_PYTHON_IMAGE:?expected local Python 3.11+ runtime image}
runtime="$root/forever-auction"
test "$(sudo -n cat "$runtime/current/REVISION")" = "$rev"
test "$(docker inspect wowarcana-dev-edge-1 --format '{{index .Config.Labels "com.docker.compose.project.working_dir"}}')" = "$root"
printf '%s  %s\n' 1981c5fcee1e10265ba90436df9411c251892d39212f5aff98e3de3b44985234 "$db" | sha256sum --status -c
sudo -n install -m 0644 "$db" "$runtime/db.json"
sudo -n install -d -o 65534 -g 65534 -m 0700 "$runtime/state"
config=$(mktemp)
trap 'rm -f -- "$config"' EXIT
git show "$rev:infra/deploy/compose.forever-auction-dev.yml" > "$config"
sudo -n install -m 0644 "$config" "$runtime/compose.yml"
container=wowarcana-dev-forever-market-1
# Stop the old worker from claiming another job. New submissions stay queued in
# SQLite while the current combat run finishes and across the container swap.
old=$(docker exec "$container" cat /release/REVISION 2>/dev/null || :)
if test -n "$old" && test "$old" != "$rev"; then
    docker exec "$container" python -c '
import sqlite3,sys
with sqlite3.connect("/state/jobs.sqlite",timeout=10) as db:
    db.execute("CREATE TABLE IF NOT EXISTS drain(revision TEXT PRIMARY KEY)")
    db.execute("INSERT OR REPLACE INTO drain VALUES (?)",(sys.argv[1],))' "$old"
    while true; do
        running=$(docker exec "$container" python -c '
import sqlite3
with sqlite3.connect("/state/jobs.sqlite",timeout=10) as db:
    print(db.execute("SELECT COUNT(*) FROM jobs WHERE state=?",("running",)).fetchone()[0])')
        if test "$running" = 0; then break; fi
        sleep 2
    done
fi
start_service() {
    sudo -n env FOREVER_PYTHON_IMAGE="$image" FOREVER_RELEASE="$runtime/releases/$1" \
        docker compose --env-file "$root/auth.env" -f "$runtime/compose.yml" up -d --wait --wait-timeout 90
}
if ! start_service "$rev"; then
    if test -n "$old" && test "$old" != "$rev"; then
        start_service "$old"
        docker exec "$container" python -c '
import sqlite3,sys
with sqlite3.connect("/state/jobs.sqlite",timeout=10) as db:
    db.execute("DELETE FROM drain WHERE revision=?",(sys.argv[1],))' "$old"
    fi
    exit 1
fi
docker exec wowarcana-dev-forever-market-1 python -c \
    'import json,sys,urllib.request; assert json.load(urllib.request.urlopen("http://127.0.0.1:8192/health"))["revision"]==sys.argv[1]' "$rev"
