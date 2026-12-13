#!/bin/sh
# Separate, non-deployable comparison build. The release manifest remains pinned.
set -eu
checkout=${1:?expected WoWSims checkout}
dest=${2:?expected new output folder}
here=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
revision=9d41fb062cec6ed1998a20ab24d83f02e7c7772e
test "$(git -C "$checkout" rev-parse "$revision^{commit}")" = "$revision"
test "$(git -C "$checkout" show "$revision:assets/database/db.json" | sha256sum | cut -d' ' -f1)" = 52fb54e020eccc2d2e5cab6fdba77bdd044501bb393be03c984e1c8ddb71b7f3
temp=$(mktemp -d)
trap 'rm -rf -- "$temp"' EXIT
mkdir "$temp/reference"
cp "$here"/build.sh "$here"/*.go "$here"/*.patch "$temp/reference/"
printf '{"revisions":{"wowSims":"%s"}}\n' "$revision" > "$temp/coverage.json"
mode=--effect-control
case "${3:-}" in
  --rod-control) mode=--rod-control ;;
  "") ;;
  --disabled)
    cat "$here/disable-december-pair.patch" >> "$temp/reference/slot-bonus.patch"
    sed -i "s/git apply /git apply --unidiff-zero /" "$temp/reference/build.sh" ;;
  *) exit 1 ;;
esac
sh "$temp/reference/build.sh" "$checkout" "$dest" "$mode"
test "$(cat "$dest/WOWSIMS-REVISION")" = "$revision"
printf "%s\n" "${3:-comparison}" > "$dest/COMPARISON-MODE"
