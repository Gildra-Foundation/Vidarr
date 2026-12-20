#!/bin/sh
set -eu
cd "$(dirname "$0")"
out="${1:?expected absolute output directory}"
mkdir -p "$out"
target="${CARGO_TARGET_DIR:-$PWD/target}"
case "${2:-all}" in
  wasm|all)
    cargo build --locked --release --target wasm32-unknown-unknown
    cp "$target/wasm32-unknown-unknown/release/gear.wasm" "$out/.gear.wasm.$$"
    mv -f "$out/.gear.wasm.$$" "$out/gear.wasm"
    ;;
esac
case "${2:-all}" in
  native|all)
    cargo build --locked --release
    cp "$target/release/libgear.so" "$out/.libgear.so.$$"
    mv -f "$out/.libgear.so.$$" "$out/libgear.so"
    ;;
  wasm) ;;
  *) exit 2 ;;
esac
