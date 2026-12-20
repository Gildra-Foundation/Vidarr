#!/bin/sh
# Differential tests. Cargo can use a populated offline cache. Build both artifacts first so a missing module
# cannot silently turn this into a reference-only run.
set -eu
cd "$(dirname "$0")/../.."
out=$(mktemp -d)
trap 'rm -rf -- "$out"' EXIT
out=$(realpath "$out")
packages/gear-core/build.sh "$out"
export GILDRA_GEAR_LIBRARY="$out/libgear.so"
export GILDRA_GEAR_WASM="$out/gear.wasm"
cargo test --locked --manifest-path packages/gear-core/Cargo.toml
python3 -B -m unittest discover -s scripts/forever-auction -q
node --experimental-strip-types --no-warnings --import ./apps/web/tests/auction/resolve.mjs \
  --test apps/web/tests/auction/rust/*.mjs
npm run test:auction-gear -w @gildra/web
if [ "${1:-}" = "--reliability" ]; then
    npm run test:auction-reliability -w @gildra/web -- --output-dir "$out/reliability"
fi
