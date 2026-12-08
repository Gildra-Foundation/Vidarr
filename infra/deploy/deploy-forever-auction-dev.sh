#!/usr/bin/env bash
# Install and test one Forever scorer release on the active WowArcana dev host.
set -euo pipefail

rev=$(git rev-parse --verify "${1:?expected Git revision}^{commit}")
bundle=${2:?expected built engine path or - for an inventory-only release}
database=$(realpath "${3:?expected pinned WoWSims database JSON}")
eu110=$(realpath "${4:?expected EU house 110 snapshot gzip}")
eu111=$(realpath "${5:?expected EU house 111 snapshot gzip}")
image=${FOREVER_TEST_IMAGE:?set FOREVER_TEST_IMAGE to a local Python 3.11+ Docker image}
root=/opt/wowarcana-dev/forever-auction
test "$(docker inspect wowarcana-dev-edge-1 --format '{{index .Config.Labels "com.docker.compose.project.working_dir"}}')" = /opt/wowarcana-dev
curl -fsS -o /dev/null --max-time 10 http://127.0.0.1:3240/
sudo -n install -d -m 0755 "$root/releases"
previous=$(sudo -n readlink "$root/current" || :)
scratch=$(mktemp -d)
cleanup() { rm -rf -- "$scratch"; }
trap cleanup EXIT
git archive "$rev" scripts/forever-auction | tar -xf - -C "$scratch"
release="$scratch/scripts/forever-auction"
if test -f "$release/score.rs"; then
    cp -aT "$bundle" "$release/engine"
    python3 - "$release" <<'PY'
import json
from pathlib import Path
import sys
release = Path(sys.argv[1])
expected = json.loads((release/"coverage.json").read_bytes())["revisions"]["foreverSims"]
assert (release/"engine/FOREVERSIMS-REVISION").read_text().strip() == expected, "Wrong engine revision"
PY
fi
if test -f "$release/reference_calibrate.py"; then
    cp -aT "${FOREVER_REFERENCE_BUNDLE:?expected pinned WoWSims probe bundle}" "$release/reference-engine"
    if test -f "$release/set_effects.py"; then test -x "$release/reference-engine/set-delta"; fi
fi
printf '%s\n' "$rev" > "$release/REVISION"
run_test() {
    docker run --rm --network none --read-only --user 65534:65534 --cpus 2 --memory 1g \
        --cap-drop=ALL --security-opt no-new-privileges --label org.wowarcana.environment=dev \
        --tmpfs /tmp:rw,size=64m,mode=1777 -e PYTHONDONTWRITEBYTECODE=1 \
        -v "$release:/release:ro" -v "$database:/db.json:ro" \
        -v "$eu110:/eu110.json.gz:ro" -v "$eu111:/eu111.json.gz:ro" \
        -w /release --entrypoint python "$image" "$@"
}
run_test -m unittest discover -s . -q
if test -f "$release/verify_native.py"; then run_test verify_native.py /release/engine; fi
if test -f "$release/verify_ratings.py"; then
    run_test verify_ratings.py /release/engine /db.json /eu110.json.gz > "$scratch/ratings"
    cmp "$release/benchmarks/market-rating-weapons.json" "$scratch/ratings"
fi
if test -f "$release/slot_ratings.py"; then
    run_test slot_ratings.py /release/engine benchmarks/rating-slot-matrix.json.gz --check
fi
if test -f "$release/verify_auctions.py"; then
    run_test verify_auctions.py /release/engine /db.json benchmarks/market-slices.json.gz \
        benchmarks/market-controls.json.gz --snapshots /eu110.json.gz /eu111.json.gz --check
fi
if test -f "$release/verify_market_power.py"; then
    run_test verify_market_power.py /release/engine /db.json /eu111.json.gz > "$scratch/power"
    cmp "$release/benchmarks/market-power.json" "$scratch/power"
fi
if test -f "$release/market_weights.py"; then
    run_test market_weights.py /release/engine benchmarks/market-stat-matrix.json.gz --check
fi
if test -f "$release/verify_weight_ranking.py"; then
    # Successful replays can be reused only for identical code, binaries and inputs.
    ranking_inputs=(auctions.py calibrate.py inventory.py market_stats.py slot_ratings.py coverage.json
        verify_weight_ranking.py verify_auctions.py engine/gildra_score benchmarks/market-{slices,controls,heldout-rank}.json.gz)
    (cd "$release" && sha256sum "${ranking_inputs[@]}" engine/data/*.json) > "$release/HELDOUT-INPUTS"
    if ! sudo -n test -s "$root/current/HELDOUT-INPUTS" || ! sudo -n bash -c \
        'cd "$1" && sha256sum --status -c "$2"' _ "$root/current" "$release/HELDOUT-INPUTS"; then
        run_test verify_weight_ranking.py /release/engine /db.json benchmarks/market-slices.json.gz \
            benchmarks/market-controls.json.gz benchmarks/market-heldout-rank.json.gz --check
    fi
fi
if test -f "$release/reference_calibrate.py"; then
    (cd "$release" && sha256sum reference_calibrate.py calibrate.py slot_ratings.py coverage.json \
        reference/controls.json.gz reference-engine/{score,WOWSIMS-REVISION} \
        benchmarks/reference-market-stats.json.gz) > "$release/REFERENCE-INPUTS"
    if ! sudo -n cmp -s "$root/current/REFERENCE-INPUTS" "$release/REFERENCE-INPUTS"; then
        run_test reference_calibrate.py /release/reference-engine benchmarks/reference-market-stats.json.gz --check
    fi
fi
if test -f "$release/verify_variants.py"; then
    run_test verify_variants.py /release/reference-engine /db.json /eu110.json.gz /eu111.json.gz
fi
if test -f "$release/verify_weight_context.py"; then
    (cd "$release" && sha256sum verify_weight_context.py market_jobs.py player_gear.py variants.py \
        equipment-rules.json reference_calibrate.py reference/controls.json.gz reference-engine/score \
        benchmarks/weapon-weight-context.json.gz) > "$release/WEAPON-CONTEXT-INPUTS"
    if ! sudo -n cmp -s "$root/current/WEAPON-CONTEXT-INPUTS" "$release/WEAPON-CONTEXT-INPUTS"; then
        run_test verify_weight_context.py /release/reference-engine/score /db.json benchmarks/weapon-weight-context.json.gz
    fi
fi
if test -f "$release/benchmarks/dev-site-classes.json.gz"; then
    (cd "$release" && sha256sum verify_site_search.py auctions.py variants.py player_gear.py market_jobs.py \
        equipment-rules.json reference_calibrate.py reference/controls.json.gz reference-engine/score \
        benchmarks/dev-site-{classes,quick,value}.json.gz) > "$release/DEV-SITE-INPUTS"
    if ! sudo -n cmp -s "$root/current/DEV-SITE-INPUTS" "$release/DEV-SITE-INPUTS"; then
        run_test verify_site_search.py replay /db.json /release/reference-engine/score benchmarks/dev-site-classes.json.gz
        run_test verify_site_search.py replay-quick /db.json /release/reference-engine/score benchmarks/dev-site-quick.json.gz
        run_test verify_site_search.py replay-value /db.json /release/reference-engine/score benchmarks/dev-site-value.json.gz
    fi
fi
if test -f "$release/verify_hand_weights.py"; then
    run_test verify_hand_weights.py /release/reference-engine/score benchmarks/weapon-dps-weights.json.gz --check
fi
# Publish only the checked directory. Serialize activation and detect concurrent changes.
sudo -n flock "$root/deploy.lock" bash -eu -o pipefail -c '
    root=$1; rev=$2; release=$3; expected=$4
    current=$(readlink "$root/current" || :)
    test "$current" = "$expected" || test "$current" = "releases/$rev"
    if test -d "$root/releases/$rev"; then
        diff -qr "$root/releases/$rev" "$release"
    else
        pending=$(mktemp -d "$root/releases/.new-XXXXXXXX")
        trap '\''rm -rf -- "$pending"'\'' EXIT
        cp -aT "$release" "$pending"
        chown -R root:root "$pending"
        mv -T "$pending" "$root/releases/$rev"
    fi
    if test "$current" != "releases/$rev"; then
        ln -s "releases/$rev" "$root/next-$$"
        mv -Tf "$root/next-$$" "$root/current"
    fi
    test "$(cat "$root/current/REVISION")" = "$rev"
' _ "$root" "$rev" "$release" "$previous"
curl -fsS -o /dev/null --max-time 15 -w 'dev.wowarcana.com HTTP %{http_code}\n' https://dev.wowarcana.com/
printf 'Forever dev release %s\n' "$rev"
