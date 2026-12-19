#!/bin/sh
set -eu
cd "$(dirname "$0")"
out="${1:?expected absolute output directory}"
mkdir -p "$out"
case "${2:-all}" in
  wasm|all) rustc --edition 2021 --target wasm32-unknown-unknown -O --crate-type cdylib lib.rs -o "$out/gear.wasm" ;;
esac
case "${2:-all}" in
  native|all) rustc --edition 2021 -O --crate-type cdylib lib.rs -o "$out/libgear.so" ;;
  wasm) ;;
  *) exit 2 ;;
esac
