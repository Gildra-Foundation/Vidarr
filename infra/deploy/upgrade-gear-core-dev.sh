#!/usr/bin/env bash
# Upgrade only selection/queue code on an existing, verified Forever DEV release.
set -euo pipefail
root=/opt/wowarcana-dev/forever-auction
container=wowarcana-dev-forever-market-1
rev=$(git rev-parse --verify "${1:?expected checked dev revision}^{commit}")
db=$(realpath "${2:?expected pinned WoWSims database JSON}")
old=$(sudo -n cat "$root/current/REVISION")
test "$(sudo -n readlink "$root/current")" = "releases/$old"
test "$old" = "$(docker exec "$container" cat /release/REVISION)"
test "$old" != "$rev"
image=$(docker inspect -f '{{.Image}}' "$container")
git diff --exit-code --quiet "$old" "$rev" -- scripts/forever-auction \
  apps/web/data/wow/forever/picker-effects.json infra/deploy/compose.forever-auction-dev.yml \
  ':!scripts/forever-auction/gear_core.py' ':!scripts/forever-auction/market_search.py' \
  ':!scripts/forever-auction/serve_market.py' ':!scripts/forever-auction/test_*.py' \
  ':!scripts/forever-auction/auctions.py' ':!scripts/forever-auction/improvements.py' \
  ':!scripts/forever-auction/combat_batches.py' ':!scripts/forever-auction/market_jobs.py' \
  ':!scripts/forever-auction/owned_items.py' ':!scripts/forever-auction/player_gear.py' \
  ':!scripts/forever-auction/reference_calibrate.py' ':!scripts/forever-auction/set_effects.py' \
  ':!scripts/forever-auction/stat_corners.py' ':!scripts/forever-auction/stat_curves.py' \
  ':!scripts/forever-auction/benchmark_worker.py'
sudo -n cmp -s "$root/db.json" "$db"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
chmod 755 "$tmp"
git archive "$rev" -- scripts/forever-auction packages/gear-core scripts/fixtures \
  apps/web/data/wow/forever/picker-effects.json infra/deploy/activate-forever-market-dev.sh | tar -x -C "$tmp"
src=$tmp/scripts/forever-auction
"$tmp/packages/gear-core/build.sh" "$src" native
printf '%s\n' "$rev" > "$src/REVISION"
for dir in engine reference-engine raid-engine; do
    sudo -n cp -a "$root/releases/$old/$dir" "$src/"
    sudo -n chown -R "$(id -u):$(id -g)" "$src/$dir"
done
docker run --rm --cpus=2 --memory=1300m --network none --read-only --user 65534:65534 \
  --cap-drop=ALL --security-opt no-new-privileges --tmpfs /tmp:rw,size=80m,mode=1777 \
  -e GILDRA_GEAR_REQUIRED=1 -e PYTHONDONTWRITEBYTECODE=1 -e GOMAXPROCS=2 -v "$tmp:/repo:ro" -w /repo/scripts/forever-auction \
  --entrypoint python "$image" -m unittest discover -s . -q
# Serialize against other deploys. Run release logic (including git) as the caller.
sudo -n flock -n "$root/deploy.lock" sudo -n -u "$(id -un)" bash -euo pipefail -s -- \
    "$root" "$old" "$rev" "$src" "$tmp" "$db" "$image" <<'ACTIVATE'
root=$1 old=$2 rev=$3 src=$4 tmp=$5 db=$6 image=$7
test "$(sudo -n readlink "$root/current")" = "releases/$old"
dest=$root/releases/$rev
sudo -n mkdir -m 755 "$dest"
sudo -n cp -aT "$src" "$dest"
sudo -n chown -R root:root "$dest"
sudo -n python3 - "$root/state/jobs.sqlite" "$root/../releases/gear-$rev" <<'PY'
import os, sqlite3, sys
source, directory = sys.argv[1:]
os.mkdir(directory, 0o700)
with sqlite3.connect("file:"+source+"?mode=ro", uri=True) as db, sqlite3.connect(directory+"/jobs.sqlite") as backup:
    db.backup(backup)
    if backup.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
        raise RuntimeError("Invalid DEV queue backup")
PY
switch() {
    sudo -n ln -s "releases/$1" "$root/.next-$rev"
    sudo -n mv -Tf "$root/.next-$rev" "$root/current"
}
switch "$rev"
if ! FOREVER_PYTHON_IMAGE="$image" bash "$tmp/infra/deploy/activate-forever-market-dev.sh" "$rev" "$db"; then
    switch "$old"
    exit 1
fi
ACTIVATE
