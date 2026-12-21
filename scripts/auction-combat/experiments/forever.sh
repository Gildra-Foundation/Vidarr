#!/bin/sh
# Run only against a disposable copy of the pinned, patched score-branch-pgo tree.
set -eu
here=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cp -R "$1" "$tmp/src"
cd "$tmp/src"
test -f sim/core/auction_apl_test.go
cp "$here/compare_test.go.txt" sim/core/tuning_test.go
export CGO_ENABLED=0
check() {
  go test -tags=with_db ./sim/core -run '^TestAuction(Compare|ShortCircuit)$'
  go build -trimpath -buildvcs=false -pgo="$here/../../forever-auction/reference/auction.pprof" \
      -tags=with_db -o "$tmp/$1" ./cmd/gildra-probe
  "$tmp/$1" <"$tmp/training" >"$tmp/$1.out"
}
python3 -B "$here/../forever_samples.py" --training >"$tmp/training"
check original
for experiment in const pointer
do
  git apply --unidiff-zero "$here/$experiment.patch"
  check "$experiment"
  cmp "$tmp/original.out" "$tmp/$experiment.out"
  python3 -B "$here/../paired_combat.py" "$tmp/original" "$tmp/$experiment"
  git apply -R --unidiff-zero "$here/$experiment.patch"
done
