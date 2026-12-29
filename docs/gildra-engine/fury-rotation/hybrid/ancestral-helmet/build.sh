#!/usr/bin/env bash
# Use a clean Cargo target directory for an independent reproduction.
set -euo pipefail
k=$(dirname "$0")
: "${CARGO_TARGET_DIR:?set CARGO_TARGET_DIR to a fresh build directory}"
cargo build --lib --release --offline --locked -j2
root="$CARGO_TARGET_DIR/release"
deps=()
while IFS= read -r dir; do
    deps+=(-L "dependency=$dir")
done < <(find "$root" \( -name '*.rlib' -o -name '*.so' \) -printf '%h\n' | sort -u)
mapfile -t libs < <(find "$root" -name 'libretail_formulas-*.rlib')
test "${#libs[@]}" = 1
rustc -O --edition 2021 "${deps[@]}" \
    --extern retail_formulas="${libs[0]}" \
    --extern retail_market="$root/libretail_market.rlib" \
    "$k/pair.rs" -o "$CARGO_TARGET_DIR/pair"
