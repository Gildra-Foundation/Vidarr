#!/bin/sh
# Build the native bridge and matching catalog from the same upstream revision.
set -eu
checkout=${1:?expected ForeverSims Git checkout}
dest=${2:?expected new engine bundle directory}
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
revision=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["revisions"]["foreverSims"])' "$here/coverage.json")
mkdir -p "$(dirname "$dest")"
dest=$(CDPATH= cd -- "$(dirname "$dest")" && pwd)/$(basename "$dest")
scratch=$(mktemp -d "$(dirname "$dest")/.forever-build.XXXXXX")
trap 'rm -rf "$scratch"' EXIT
test ! -e "$dest"
git -C "$checkout" archive -o "$scratch/source.tar" "$revision" engine-rs web/data LICENSE
tar xf "$scratch/source.tar" -C "$scratch"
(cd "$scratch" && git apply "$here/gear-bonus.patch")
(cd "$scratch" && git apply "$here/piercing.patch")
cp "$here/piercing.rs" "$scratch/engine-rs/src/"
cp "$here/score.rs" "$scratch/engine-rs/src/bin/gildra_score.rs"
(cd "$scratch" && git apply "$here/justice.patch")
cp "$here/justice.rs" "$scratch/engine-rs/src/"
(cd "$scratch" && git apply "$here/second-wind.patch")
mode=${3:-}
eye=false
book=false
slot_probe=false
case "$mode" in
    --book-dev) mode=--caster-dev; eye=true; book=true ;;
    --book-slot-control) mode=--caster-dev; eye=true; book=true; slot_probe=true ;;
    --book-control) mode=--caster-control; eye=true; book=true ;;
    --eye-dev) mode=--caster-dev; eye=true ;;
    --eye-control) mode=--caster-control; eye=true ;;
esac
case "$mode" in
    --caster-dev|--force-dev|--lash-dev) set -- "$1" "$2" --axe-dev ;;
    --caster-control|--force-control|--lash-control) set -- "$1" "$2" --axe-control ;;
esac
case "${3:-}" in
    --axe-dev|--axe-control|--axe-health-control)
        (cd "$scratch" && git apply "$here/relic.patch" && git apply "$here/rogue-axe.patch")
        case "$mode" in
            --caster-dev|--caster-control|--force-dev|--force-control|--lash-dev|--lash-control) (cd "$scratch" && git apply "$here/flame-lash.patch") ;;
        esac
        case "$mode" in
            --caster-dev|--caster-control|--force-dev|--force-control) (cd "$scratch" && git apply "$here/force.patch") ;;
        esac
        case "$mode" in
            --caster-dev|--caster-control) (cd "$scratch" && git apply "$here/caster.patch") ;;
        esac
        if [ "$eye" = true ]; then
            (cd "$scratch" && git apply "$here/murloc-eye.patch")
        fi
        if [ "$book" = true ]; then
            (cd "$scratch" && git apply "$here/skeleton.patch")
        fi
        if [ "$mode" = --caster-control ]; then
            (cd "$scratch" && git apply "$here/caster-control.patch")
        elif [ "$mode" = --force-control ]; then
            (cd "$scratch" && git apply "$here/force-control.patch")
        elif [ "$mode" = --lash-control ]; then
            (cd "$scratch" && git apply "$here/lash-control.patch")
        fi
        if [ "$3" = --axe-health-control ]; then
            (cd "$scratch" && git apply "$here/slot-control.patch" && git apply "$here/health-control.patch")
        elif [ "$3" = --axe-control ]; then
            (cd "$scratch" && git apply "$here/slot-control.patch" && git apply "$here/melee-control.patch")
        fi
        ;;
    --relic-dev|--relic-control)
        (cd "$scratch" && git apply "$here/relic.patch")
        if [ "$3" = --relic-control ]; then
            (cd "$scratch" && git apply "$here/slot-control.patch" && git apply "$here/relic-control.patch")
        fi
        ;;
    --mana-control) (cd "$scratch" && git apply "$here/second-wind-control.patch") ;;
    --justice-control)
        (cd "$scratch" && git apply "$here/justice-control.patch")
        cat "$here/justice_control.rs" >> "$scratch/engine-rs/src/justice.rs"
        ;;
    "") ;;
    --melee-control)
        (cd "$scratch" && git apply "$here/slot-control.patch" && git apply "$here/melee-control.patch")
        ;;
    --ranged-control)
        (cd "$scratch" && git apply "$here/slot-control.patch" && git apply "$here/ranged-control.patch")
        ;;
    --skill-control)
        (cd "$scratch" && git apply "$here/skill-control.patch" && git apply "$here/slot-control.patch" && git apply "$here/health-control.patch")
        ;;
    --health-control)
        (cd "$scratch" && git apply "$here/slot-control.patch" && git apply "$here/health-control.patch")
        ;;
    --slot-control)
        (cd "$scratch" && git apply "$here/slot-control.patch")
        ;;
    *) echo "Unknown build option" >&2; exit 2 ;;
esac
if [ "$slot_probe" = true ]; then
    (cd "$scratch" && git apply "$here/slot-control.patch")
fi
target=${CARGO_TARGET_DIR:-"$scratch/target"}
cargo build --locked --release --target-dir "$target" --manifest-path "$scratch/engine-rs/Cargo.toml" --bin gildra_score
mkdir "$scratch/bundle"
cp "$target/release/gildra_score" "$scratch/bundle/"
cp -r "$scratch/web/data" "$scratch/bundle/data"
python3 "$here/catalog_ratings.py" install "$scratch/bundle/data"
cp "$scratch/LICENSE" "$scratch/bundle/FOREVERSIMS-LICENSE"
printf '%s\n' "$revision" > "$scratch/bundle/FOREVERSIMS-REVISION"
if [ "${3:-}" = --axe-dev ] || [ "${3:-}" = --axe-control ] || [ "${3:-}" = --axe-health-control ]; then
    sha256sum "$here/rogue-axe.patch" | cut -d' ' -f1 > "$scratch/bundle/AXE-REVISION"
fi
if [ "${3:-}" = --relic-dev ] || [ "${3:-}" = --axe-dev ] || [ "${3:-}" = --axe-health-control ]; then
    sha256sum "$here/relic.patch" | cut -d' ' -f1 > "$scratch/bundle/RELIC-REVISION"
fi
if [ -z "${3:-}" ] || [ "${3:-}" = --slot-control ] || [ "${3:-}" = --relic-dev ] || [ "${3:-}" = --axe-dev ] || [ "${3:-}" = --axe-health-control ]; then
    cat "$here/justice.rs" "$here/justice.patch" | sha256sum | cut -d' ' -f1 > "$scratch/bundle/JUSTICE-REVISION"
    sha256sum "$here/second-wind.patch" | cut -d' ' -f1 > "$scratch/bundle/MANA-REVISION"
fi
case "$mode" in
    --caster-dev|--caster-control|--force-dev|--force-control|--lash-dev|--lash-control)
        sha256sum "$here/flame-lash.patch" | cut -d' ' -f1 > "$scratch/bundle/LASH-REVISION"
        ;;
esac
case "$mode" in
    --caster-dev|--caster-control|--force-dev|--force-control)
        sha256sum "$here/force.patch" | cut -d' ' -f1 > "$scratch/bundle/FORCE-REVISION"
        ;;
esac
case "$mode" in
    --caster-dev|--caster-control)
        sha256sum "$here/caster.patch" | cut -d' ' -f1 > "$scratch/bundle/CASTER-REVISION"
        ;;
esac
if [ "$eye" = true ]; then
    sha256sum "$here/murloc-eye.patch" | cut -d' ' -f1 > "$scratch/bundle/EYE-REVISION"
fi
if [ "$book" = true ]; then
    sha256sum "$here/skeleton.patch" | cut -d' ' -f1 > "$scratch/bundle/BOOK-REVISION"
fi
mv -T "$scratch/bundle" "$dest"
