#!/bin/sh
# Called by build.sh --auction-control after building the pinned pair+eye scorer.
set -eu
here=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
cd "$1"
export CGO_ENABLED=0
build() {
  output=$1
  shift
  go build -trimpath -buildvcs=false -tags=with_db "$@" -o "bundle/$output" ./cmd/gildra-probe
}

# Keep the instrumentation in a disposable binary. The profile includes
# only the bundled nine public class examples on separate training seeds.
main=cmd/gildra-probe/main.go
cp "$main" original-main.txt
sed -i '/"os"/a\	"runtime/pprof"
  /^func main() {/a\	f,err:=os.Create(os.Args[1]);if err!=nil{panic(err)};defer f.Close();if err:=pprof.StartCPUProfile(f);err!=nil{panic(err)};defer pprof.StopCPUProfile()' "$main"
build probe
mv original-main.txt "$main"
python3 "$here/../../auction-combat/forever_samples.py" --training >training.jsonl
bundle/probe "$PWD/bundle/auction.pprof" <training.jsonl >profiled.out
bundle/score-pair <training.jsonl >original.out
cmp profiled.out original.out
rm bundle/probe
build score-pgo -pgo="$PWD/bundle/auction.pprof"
bundle/score-pgo <training.jsonl >optimized.out
cmp original.out optimized.out

# Preserve the existing binary for ordinary raid results and effect controls.
git apply --unidiff-zero "$here/score-only.patch"
sed -i 's/core.RunRaidSim(req)/core.RunAuctionSim(req)/' "$main"
grep -q 'core.RunAuctionSim(req)' "$main"
build score-auction
build score-auction-pgo -pgo="$PWD/bundle/auction.pprof"
for candidate in score-auction score-auction-pgo; do
  "bundle/$candidate" <training.jsonl >optimized.out
  cmp original.out optimized.out
done

# Apply only to the separate auction executable. Pin the measured public demo
# profile for reproducibility. Regenerating a CPU profile is sampling-dependent.
git apply --unidiff-zero "$here/auction-apl.patch"
cp "$here/auction-apl_test.go.txt" sim/core/auction_apl_test.go
go test -tags=with_db ./sim/core -run '^TestAuctionShortCircuit$'
build score-branch
build score-branch-pgo -pgo="$here/auction.pprof"
for candidate in score-branch score-branch-pgo; do
  "bundle/$candidate" <training.jsonl >optimized.out
  cmp original.out optimized.out
done
