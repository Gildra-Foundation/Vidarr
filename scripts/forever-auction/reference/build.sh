#!/bin/sh
# Build the offline reference probe with the pinned game data embedded.
set -eu
checkout=${1:?expected WoWSims Forever Git checkout}
dest=${2:?expected new reference bundle directory}
here=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
revision=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["revisions"]["wowSims"])' "$here/../coverage.json")
test ! -e "$dest"
mkdir -p "$(dirname "$dest")"
scratch=$(mktemp -d "$(dirname "$dest")/.forever-reference.XXXXXXXX")
trap 'rm -rf -- "$scratch"' EXIT
git -C "$checkout" archive -o "$scratch/source.tar" "$revision" proto sim assets buf.yaml go.mod go.sum LICENSE
tar xf "$scratch/source.tar" -C "$scratch"
(cd "$scratch" && git apply "$here/slot-bonus.patch")
mkdir -p "$scratch/cmd/gildra-probe" "$scratch/bundle"
cp "$here/score.go" "$scratch/cmd/gildra-probe/main.go"
(cd "$scratch" && buf generate --template '{"version":"v2","plugins":[{"local":"protoc-gen-go","out":"sim/core","opt":["Mgoogle/protobuf/descriptor.proto=google.golang.org/protobuf/types/descriptorpb"]}]}'
 CGO_ENABLED=0 go build -trimpath -buildvcs=false -tags=with_db -o bundle/score ./cmd/gildra-probe)
cp "$scratch/LICENSE" "$scratch/bundle/LICENSE"
printf '%s\n' "$revision" > "$scratch/bundle/WOWSIMS-REVISION"
mv "$scratch/bundle" "$dest"
