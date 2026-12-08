#!/usr/bin/env bash
# Run from any checkout. Supply the immutable engine bundles for real replays.
set -euo pipefail
cd "$(dirname "$0")/.."
root=$PWD
: "${FOREVER_DATABASE:?Provide the pinned Forever db.json}"
db=$(realpath "$FOREVER_DATABASE")
out=$(realpath -m "${GEAR_REPORT_DIR:-.artifacts/gear-editions}")
mkdir -p "$out"
python3 -m unittest discover -s scripts/forever-auction
python3 scripts/test_retail_role_log.py
python3 scripts/forever-auction/package_bank_export.py
python3 scripts/forever-auction/verify_bank_export.py --out "$out/forever-bank-format.json"
python3 scripts/forever-auction/picker_media.py "$db"
python3 scripts/forever-auction/picker_regen.py "$db" | cmp - apps/web/data/wow/forever/picker-regen.json
python3 scripts/forever-auction/suffix_drops.py --database "$db"
python3 scripts/forever-auction/loot_catalog.py --database "$db" --report "$out/drops.json"
(
  cd apps/web
  args=(--experimental-transform-types --no-warnings --import ./tests/auction/resolve.mjs)
  node "${args[@]}" scripts/verify-gear-roll-icons.mjs "$out"
  for test in scripts/test-{farm-*,gear-farm*}.mjs; do
    [[ "$test" == *test-farm-run-report* ]] && continue
    echo "TEST $test"
    node "${args[@]}" "$test"
  done
  node "${args[@]}" --test tests/atlas/{upgradePlan,characterGearIcons}.test.ts tests/auction/completion/{enhancement-integration,retail-weights,owned-enhancement,enhancement-concurrency,enhancement-mode,enhancement-metadata,gear-callers-native,enhancement-scenario-finalists,enhancement-exhaustive}.test.mjs
)
if [[ ${1:-} == --replay ]]; then
  python3 "$root/scripts/forever-auction/native_loot.py" --bundle "${FOREVER_NATIVE_BUNDLE:?}" --database "$db" --report "$out/foreversims.json"
  python3 "$root/scripts/forever-auction/verify_loot.py" --bundle "${FOREVER_REFERENCE_BUNDLE:?}" --database "$db" --report "$out/wowsims.json"
  python3 "$root/scripts/forever-auction/verify_suffix_drops.py" --bundle "$FOREVER_REFERENCE_BUNDLE" --database "$db" --report "$out/forever-suffix-replay.json"
  python3 "$root/scripts/forever-auction/verify_native_drops.py" --bundle "$FOREVER_NATIVE_BUNDLE" --database "$db" --report "$out/native-drops.json"
fi
