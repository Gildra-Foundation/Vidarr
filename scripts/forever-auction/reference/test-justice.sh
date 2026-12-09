#!/bin/sh
# Exercise the reference implementation without changing the shipped scorer.
set -eu
checkout=${1:?expected WoWSims Forever Git checkout}
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
revision=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["revisions"]["wowSims"])' "$here/../coverage.json")
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
git -C "$checkout" archive -o "$scratch/source.tar" "$revision" proto sim assets buf.yaml go.mod go.sum
cd "$scratch"
tar xf source.tar
buf generate --template '{"version":"v2","plugins":[{"local":"protoc-gen-go","out":"sim/core","opt":["Mgoogle/protobuf/descriptor.proto=google.golang.org/protobuf/types/descriptorpb"]}]}'
CGO_ENABLED=0 go test -buildvcs=false -count=1 -tags=with_db -v ./sim/common/forever \
  -run '^Test(HandOfJusticeIsLikelierAgainstDwarves|HandOfJusticeRestsForItsRowsCooldown|FelstrikerCoversTheExtraHitsOfTheSwingThatProcsIt)$' > reference.log
cat reference.log
for test in HandOfJusticeIsLikelierAgainstDwarves HandOfJusticeRestsForItsRowsCooldown FelstrikerCoversTheExtraHitsOfTheSwingThatProcsIt/Hand_of_Justice; do
    grep -Fq -- "--- PASS: Test$test (" reference.log
done
