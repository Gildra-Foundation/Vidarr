#!/usr/bin/env bash
# Build the isolated revision used for the A/B reports. Run from standalone/retail-market.
set -euo pipefail
out=$(realpath "$1")
report=$(realpath "$(dirname "$0")")
root=$(git rev-parse --show-toplevel)
rev=${2:-$(git log -1 --format=%H --diff-filter=A -- "$report/build.sh")}
test -n "$rev"
mkdir "$out/tree"
cd "$root"
git archive 3b5cb3f8 standalone/{retail-market,retail-formulas,fury-poc} \
  packages/gear-core/{retail_equip,mid2_sets}.rs | tar -xf - -C "$out/tree"
git archive "$rev" standalone/retail-market/{src/main.rs,tests/final.rs} \
  standalone/retail-formulas/fury/rotation/hybrid/{gear.rs,gear} | tar -xf - -C "$out/tree"
ln -s "$root/apps" "$out/tree/apps"
cd "$out/tree/standalone/retail-market"
export CARGO_TARGET_DIR="$out/target"
cargo build --offline --locked --release
cargo test --offline --locked --release --test final -- --test-threads=1
if [[ ${MUTATE:-0} == 1 ]]; then
  python3 -B "$report/mutations.py" > "$out/mutations.csv"
fi
