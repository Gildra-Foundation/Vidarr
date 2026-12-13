#!/bin/sh
# Compile the production Rust module and compare it to the real Go functions.
set -eu
here=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
git -C "$1" archive -o "$tmp/ref.tar" 3e8c0ec07c76c20a0ca36284ecfc42a236276aa2 proto sim assets buf.yaml go.mod go.sum LICENSE ui
git -C "$2" show ea291ead6723893c4e491197b2b6eb0fcb7b35a7:engine-rs/src/rng.rs > "$tmp/rng.rs"
cp "$here/../piercing.rs" "$here/grid.rs" "$tmp/"
cd "$tmp"
tar xf ref.tar
cp "$here/arcana_test.go" sim/core/arcana_test.go
buf generate --template '{"version":"v2","plugins":[{"local":"protoc-gen-go","out":"sim/core","opt":["Mgoogle/protobuf/descriptor.proto=google.golang.org/protobuf/types/descriptorpb"]}]}'
CGO_ENABLED=0 go test -count=1 -tags=with_db -run '^Test(ArcanaPiercing|SpellPiercing|SchoolSpellPiercing|AverageResist|SpellFlaggedNoSpellPiercing)' -v ./sim/core > core.log || { cat core.log >&2; exit 1; }
grep '^ARCANA ' core.log > probabilities
test "$(wc -l < probabilities)" = 63
rustc --edition 2021 -O grid.rs
./grid < probabilities
