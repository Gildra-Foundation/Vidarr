#!/bin/sh
# Separate combat bundle for raid searches. The ordinary picker stays pinned.
set -eu
checkout=${1:?WoWSims Forever checkout}
dest=${2:?new bundle directory}
here=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
revision=90ac6342980a6248278ad1833b285864d84d47f9
test ! -e "$dest"
temp=$(mktemp -d)
trap 'rm -rf -- "$temp"' EXIT
git -C "$checkout" archive -o "$temp/source.tar" "$revision" proto sim assets buf.yaml go.mod go.sum LICENSE
tar xf "$temp/source.tar" -C "$temp"
printf '%s  %s\n' 852da362184e763ce91087a00427e7f1125b03a9f17255089694774cfd137b75 "$temp/assets/database/db.json" | sha256sum -c -
(
cd "$temp"
git apply "$here/slot-bonus.patch"
git apply --unidiff-zero "$here/queue-window.patch"
mkdir -p cmd/gildra-probe bundle
sed 's/damage.DirectAmount(sim)/damage.Roll(sim)/' "$here/murloc_eye.go" >sim/common/forever/murloc_eye.go
cp "$here/effect_control.go" sim/core/
cat >sim/core/gear_control.go <<'GO'
package core
func (e *Equipment) GearControlBonuses() SetBonusCollection { return e.getSetBonuses() }
GO
buf generate --template '{"version":"v2","plugins":[{"local":"protoc-gen-go","out":"sim/core","opt":["Mgoogle/protobuf/descriptor.proto=google.golang.org/protobuf/types/descriptorpb"]}]}'
export CGO_ENABLED=0
sh "$here/check-raid-db.sh" "$temp" raid
build() { go build -trimpath -buildvcs=false -tags=with_db -o "bundle/$1" ./cmd/gildra-probe; }
main=cmd/gildra-probe/main.go
cp "$here/score.go" "$main"
build score
bundle/score </dev/null
cp "$here/raid_control.go" sim/core/
sed '/sim.RegisterAll()/a\ core.InstallEffectControls(); core.InstallRaidControls()' "$here/score.go" > "$main"
build stripped
rm sim/core/raid_control.go
cp "$here/item_registry.go" "$main"
build registry
sed 's/^func main() {/func scoreStream() {/' "$here/score.go" > "$main"
cp "$here/set_delta.go" cmd/gildra-probe/
build set-delta
cp assets/database/db.json LICENSE bundle/
printf '%s\n' "$revision" >bundle/WOWSIMS-REVISION
)
mv "$temp/bundle" "$dest"
