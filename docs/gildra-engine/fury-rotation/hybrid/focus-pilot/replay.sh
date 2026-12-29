#!/bin/bash
# Run from the repository root with the archived Rust dependencies cached.
set -euo pipefail
out=$(mktemp -d)
echo "Replay directory $out"
p=standalone/retail-formulas/fury/rotation/hybrid
d=docs/gildra-engine/fury-rotation/hybrid/focus-pilot
old=ca8602a39fc2b16fa2f34aa83f6c13ad5cadd44b
new=$(git log -1 --diff-filter=A --format=%H -- "$d/README.md")
base=3b5cb3f8f10be8221b9057c45bb2497994df1c39
export CARGO_PROFILE_TEST_DEBUG=0 CARGO_BUILD_JOBS=2
for version in prior both; do
    tree="$out/$version"
    mkdir "$tree"
    rev="$old"
    if test "$version" = both; then
        rev="$new"
        git archive "$base" standalone/retail-market apps/web/tests/auction/completion/fixtures | tar -xf - -C "$tree"
        git archive 63763c45b7156b3fcbcaea0c4cadbcc6dbef99dd standalone/retail-market/src/main.rs | tar -xf - -C "$tree"
        git archive "$rev" standalone/retail-market/tests/final.rs "$d" | tar -xf - -C "$tree"
    fi
    git archive "$base" standalone/retail-formulas standalone/fury-poc | tar -xf - -C "$tree"
    git archive "$rev" "$p"/gear{.rs,/many.rs,/many/focus.rs} | tar -xf - -C "$tree"
    git archive "$old" "$(dirname "$d")/focus-final" | tar -xf - -C "$tree"
    export CARGO_TARGET_DIR="$tree/target"
    q="$tree/$d"
    prev="$(dirname "$q")/focus-final"
    # Same driver, with two extra close comparisons.
    mkdir -p "$q"
    sed -e 's/(1\., 0\.),/(115., 21.),/' -e 's/(5\., 0\.),/(117., 19.),/' "$prev/bench.rs" > "$q/bench.rs"
    cargo build --locked --offline --release --lib --manifest-path "$tree/standalone/retail-formulas/Cargo.toml"
    rustc --edition 2021 -O --extern retail_formulas="$CARGO_TARGET_DIR/release/libretail_formulas.rlib" "$q/bench.rs" -o "$tree/bench"
done

cd "$tree/standalone/retail-formulas"
export PYTHONPATH=".:$prev"
sha256sum -c "$q/inputs.sha256"
cargo test --locked --offline --lib -- hybrid::gear:: --test-threads=1 > "$out/gear.log"
sed -n '/^test .* \.\.\. /p' "$out/gear.log" | diff -u "$q/tests.txt" -
(cd ../retail-market && cargo test --offline --locked --release --test final -- --test-threads=1) > "$out/market.log"
sed -n '/^test .* \.\.\. /p' "$out/market.log" | diff -u "$q/market.txt" -
python3 -B "$q/mutations.py" "$out/mutations.csv" --suite pilot
cmp "$q/mutations.csv" "$out/mutations.csv"
python3 -B "$q/pilot.py" "$q/runs" | diff -u "$q/check.txt" -
python3 -B "$q/measure.py" "$out/prior/bench" "$out/both/bench" "$out/runs"
for mode in all prior both; do cmp "$q/runs/$mode.txt" "$out/runs/$mode.txt"; done
python3 -B "$q/pilot.py" "$out/runs"
