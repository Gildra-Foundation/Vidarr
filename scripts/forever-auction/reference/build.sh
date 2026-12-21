#!/bin/sh
# Build the offline reference probe with the pinned game data embedded.
set -eu
checkout=${1:?expected WoWSims Forever Git checkout}
dest=${2:?expected new reference bundle directory}
here=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
revision=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["revisions"]["wowSims"])' "$here/../coverage.json")
auction=false
if [ "${3:-}" = --auction-control ]; then
  auction=true
  set -- "$1" "$2" --pair-eye-control
fi
case "${3:-}" in ""|--use-values|--set-control|--stat-control|--mob-control|--mob-interaction|--item-registry|--health-control|--utility-control|--skill-control|--effect-control|--attack-control|--incoming-control|--mana-control|--defense-control|--pair-control|--pair-eye-control|--pair-batch-control|--rod-control|--pair-rod-control) ;; *) echo "Unexpected build option" >&2; exit 1 ;; esac
test ! -e "$dest"
mkdir -p "$(dirname "$dest")"
dest="$(cd "$(dirname "$dest")" && pwd)/$(basename "$dest")"
scratch=$(mktemp -d "$(dirname "$dest")/.forever-reference.XXXXXXXX")
trap 'rm -rf -- "$scratch"' EXIT
git -C "$checkout" archive -o "$scratch/source.tar" "$revision" proto sim assets buf.yaml go.mod go.sum LICENSE
tar xf "$scratch/source.tar" -C "$scratch"
(cd "$scratch" && git apply "$here/slot-bonus.patch")
# Reproduce the pinned ordinary scorer. Imports with conditional bonuses use build-raid.sh.
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$here/.." python3 - "$scratch/assets/database/raid-items.json" <<'PYTHON'
import json, sys
from variants import raid_base_items
items = raid_base_items()
for row in items:
    if row["id"] in (278614, 278659, 278668):
        row.pop("mobTypes")
        row["scalingOptions"]["0"].pop("mobTypeStats")
    if row["id"] == 278487:
        row.pop("limitQuantity")
with open(sys.argv[1], "w") as file:
    print(json.dumps({"items":items}, indent=2, ensure_ascii=False), file=file)
PYTHON
printf '%s  %s\n' dc3526e0c59a460e63eec1ee0bf143e6acd8dbfb8b17fc098aa0a177f1050fd4 "$scratch/assets/database/raid-items.json" | sha256sum -c -
cp "$here/raid_items.go" "$scratch/assets/database/"
sed -i '/^[[:space:]]*return db$/i\    appendRaidItems(db)' "$scratch/assets/database/loader.go"
grep -q 'appendRaidItems(db)' "$scratch/assets/database/loader.go"
mkdir -p "$scratch/cmd/gildra-probe" "$scratch/bundle"
cp "$here/score.go" "$scratch/cmd/gildra-probe/main.go"
(cd "$scratch" && buf generate --template '{"version":"v2","plugins":[{"local":"protoc-gen-go","out":"sim/core","opt":["Mgoogle/protobuf/descriptor.proto=google.golang.org/protobuf/types/descriptorpb"]}]}'
 CGO_ENABLED=0 go build -trimpath -buildvcs=false -tags=with_db -o bundle/score ./cmd/gildra-probe)
sh "$here/check-raid-db.sh" "$scratch" regular
if [ "${3:-}" = --use-values ]; then
  cp "$here/use_values.go" "$scratch/cmd/gildra-probe/main.go"
  (cd "$scratch" && CGO_ENABLED=0 go build -trimpath -buildvcs=false -tags=with_db -o bundle/use-values ./cmd/gildra-probe)
fi
if [ "${3:-}" = --skill-control ]; then
  cp "$here/skill_control.go" "$scratch/sim/core/"
  sed -i '/^[[:space:]]*sim.RegisterAll()$/a\	 core.InstallSkillControls()' "$scratch/cmd/gildra-probe/main.go"
  grep -q '^[[:space:]]*core.InstallSkillControls()$' "$scratch/cmd/gildra-probe/main.go"
  (cd "$scratch" && CGO_ENABLED=0 go build -trimpath -buildvcs=false -tags=with_db -o bundle/score-skill ./cmd/gildra-probe)
  cp "$here/set_control.go" "$scratch/cmd/gildra-probe/"
  sed -i '/^[[:space:]]*sim.RegisterAll()$/a\	disablePair()' "$scratch/cmd/gildra-probe/main.go"
  grep -q '^[[:space:]]*disablePair()$' "$scratch/cmd/gildra-probe/main.go"
  (cd "$scratch" && CGO_ENABLED=0 go build -trimpath -buildvcs=false -tags=with_db -o bundle/score-skill-no-pair ./cmd/gildra-probe)
  rm "$scratch/sim/core/skill_control.go" "$scratch/cmd/gildra-probe/set_control.go"
fi
if [ "${3:-}" = --incoming-control ]; then
  cp "$here/incoming_control.go" "$scratch/cmd/gildra-probe/"
  sed -i '/scores = result.GetRaidMetrics()/i incomingControl(result)' "$scratch/cmd/gildra-probe/main.go"
  grep -q '^incomingControl(result)' "$scratch/cmd/gildra-probe/main.go"
  (cd "$scratch" && CGO_ENABLED=0 go build -trimpath -buildvcs=false -tags=with_db -o bundle/score-incoming ./cmd/gildra-probe)
  rm "$scratch/cmd/gildra-probe/incoming_control.go"
  cp "$here/score.go" "$scratch/cmd/gildra-probe/main.go"
fi
if [ "${3:-}" = --mana-control ]; then
  cp "$here/mana_control.go" "$scratch/cmd/gildra-probe/"
  sed -i '/scores = result.GetRaidMetrics()/i manaControl(result,11819)' "$scratch/cmd/gildra-probe/main.go"
  grep -q '^manaControl(result,11819)' "$scratch/cmd/gildra-probe/main.go"
  (cd "$scratch" && CGO_ENABLED=0 go build -trimpath -buildvcs=false -tags=with_db -o bundle/score-mana ./cmd/gildra-probe)
  rm "$scratch/cmd/gildra-probe/mana_control.go"
  cp "$here/score.go" "$scratch/cmd/gildra-probe/main.go"
fi
if [ "${3:-}" = --rod-control ]; then
  cp "$here/effect_control.go" "$scratch/sim/core/"
  cp "$here/mana_control.go" "$scratch/cmd/gildra-probe/"
  sed -i '/^[[:space:]]*sim.RegisterAll()$/a\	 core.InstallEffectControls()' "$scratch/cmd/gildra-probe/main.go"
  sed -i '/scores = result.GetRaidMetrics()/i manaControl(result,18321)' "$scratch/cmd/gildra-probe/main.go"
  (cd "$scratch" && CGO_ENABLED=0 go build -trimpath -buildvcs=false -tags=with_db -o bundle/score-rod ./cmd/gildra-probe)
  rm "$scratch/sim/core/effect_control.go" "$scratch/cmd/gildra-probe/mana_control.go"
  cp "$here/score.go" "$scratch/cmd/gildra-probe/main.go"
fi
if [ "${3:-}" = --defense-control ]; then
  cp "$here/effect_control.go" "$scratch/sim/core/"
  sed -i '/^[[:space:]]*sim.RegisterAll()$/a\	 core.InstallEffectControls()' "$scratch/cmd/gildra-probe/main.go"
  grep -q '^[[:space:]]*core.InstallEffectControls()$' "$scratch/cmd/gildra-probe/main.go"
  cp "$here/incoming_control.go" "$scratch/cmd/gildra-probe/"
  sed -i '/scores = result.GetRaidMetrics()/i incomingControl(result)' "$scratch/cmd/gildra-probe/main.go"
  (cd "$scratch" && CGO_ENABLED=0 go build -trimpath -buildvcs=false -tags=with_db -o bundle/score-defense ./cmd/gildra-probe)
  rm "$scratch/sim/core/effect_control.go" "$scratch/cmd/gildra-probe/incoming_control.go"
  cp "$here/score.go" "$scratch/cmd/gildra-probe/main.go"
fi
if [ "${3:-}" = --effect-control ]; then
  cp "$here/effect_control.go" "$scratch/sim/core/"
  sed -i '/^[[:space:]]*sim.RegisterAll()$/a\	 core.InstallEffectControls()' "$scratch/cmd/gildra-probe/main.go"
  grep -q '^[[:space:]]*core.InstallEffectControls()$' "$scratch/cmd/gildra-probe/main.go"
  (cd "$scratch" && CGO_ENABLED=0 go build -trimpath -buildvcs=false -tags=with_db -o bundle/score-effect ./cmd/gildra-probe)
  rm "$scratch/sim/core/effect_control.go"
fi
if [ "${3:-}" = --utility-control ]; then
  cp "$here/utility_control.go" "$scratch/sim/core/"
  sed -i '/^[[:space:]]*sim.RegisterAll()$/a\	 core.InstallUtilityControls()' "$scratch/cmd/gildra-probe/main.go"
  grep -q '^[[:space:]]*core.InstallUtilityControls()$' "$scratch/cmd/gildra-probe/main.go"
  (cd "$scratch" && CGO_ENABLED=0 go build -trimpath -buildvcs=false -tags=with_db -o bundle/score-utility ./cmd/gildra-probe)
  rm "$scratch/sim/core/utility_control.go"
fi
if [ "${3:-}" = --attack-control ]; then
  (cd "$scratch" && git apply --unidiff-zero "$here/attack-control.patch" &&
    CGO_ENABLED=0 go build -trimpath -buildvcs=false -tags=with_db -o bundle/score-attack ./cmd/gildra-probe &&
    git apply --unidiff-zero -R "$here/attack-control.patch")
fi
if [ "${3:-}" = --health-control ]; then
  (cd "$scratch" && git apply --unidiff-zero "$here/health-control.patch" &&
    CGO_ENABLED=0 go build -trimpath -buildvcs=false -tags=with_db -o bundle/score-health ./cmd/gildra-probe &&
    git apply --unidiff-zero -R "$here/health-control.patch")
fi
if [ "${3:-}" = --set-control ]; then
  cp "$here/set_control.go" "$scratch/cmd/gildra-probe/"
  sed -i '/^[[:space:]]*sim.RegisterAll()$/a\	disablePair()' "$scratch/cmd/gildra-probe/main.go"
  grep -q '^[[:space:]]*disablePair()$' "$scratch/cmd/gildra-probe/main.go"
  (cd "$scratch" && CGO_ENABLED=0 go build -trimpath -buildvcs=false -tags=with_db -o bundle/score-no-pair ./cmd/gildra-probe)
fi
if [ "${3:-}" = --mob-control ] || [ "${3:-}" = --mob-interaction ]; then
  cp "$here/mob_control.go" "$scratch/sim/core/"
  sed -i '/^[[:space:]]*sim.RegisterAll()$/a\	 core.DisableMobBonus()' "$scratch/cmd/gildra-probe/main.go"
  grep -q '^[[:space:]]*core.DisableMobBonus()$' "$scratch/cmd/gildra-probe/main.go"
  (cd "$scratch" && CGO_ENABLED=0 go build -trimpath -buildvcs=false -tags=with_db -o bundle/score-no-mob ./cmd/gildra-probe)
  if [ "$3" = --mob-interaction ]; then
    # Change only the three offensive multipliers in this disposable source.
    # Preserve the aura activation, duration, rotation and cooldown.
    file="$scratch/sim/core/racials.go"
    cp "$file" "$scratch/racials.original"
    sed -i '/bloodFuryAura := character.NewTemporaryStatMultiplierAura/,/bloodFuryCD :=/ {
      /Stat: stats\.\(AttackPower\|RangedAttackPower\|SpellDamage\), Multiplier: 1\.1}/s/Multiplier: 1\.1}/Multiplier: 1.0}/
    }' "$file"
    test "$(diff -U0 "$scratch/racials.original" "$file" | grep -c '^+.*Multiplier: 1\.0}')" = 3
    (cd "$scratch" && CGO_ENABLED=0 go build -trimpath -buildvcs=false -tags=with_db -o bundle/audit-no-fury-no-mob ./cmd/gildra-probe)
    cp "$here/score.go" "$scratch/cmd/gildra-probe/main.go"
    (cd "$scratch" && CGO_ENABLED=0 go build -trimpath -buildvcs=false -tags=with_db -o bundle/audit-no-fury ./cmd/gildra-probe)
    mv "$scratch/racials.original" "$file"
  fi
  rm "$scratch/sim/core/mob_control.go"
fi
if [ "${3:-}" = --stat-control ]; then
  cp "$here/stat_control.go" "$scratch/cmd/gildra-probe/main.go"
  (cd "$scratch" && CGO_ENABLED=0 go build -trimpath -buildvcs=false -tags=with_db -o bundle/stats ./cmd/gildra-probe)
fi
if [ "${3:-}" = --item-registry ]; then
  cp "$here/item_registry.go" "$scratch/cmd/gildra-probe/main.go"
  (cd "$scratch" && CGO_ENABLED=0 go build -trimpath -buildvcs=false -tags=with_db -o bundle/item-registry ./cmd/gildra-probe)
fi
if [ "${3:-}" = --pair-eye-control ] || [ "${3:-}" = --pair-batch-control ] || [ "${3:-}" = --pair-control ] || [ "${3:-}" = --pair-rod-control ]; then
  if [ "$3" = --pair-eye-control ]; then
    cp "$here/murloc_eye.go" "$scratch/sim/common/forever/"
  fi
  # Keep the regular score and set-delta executables unchanged.
  file=sim/common/forever/stat_bonus_procs_auto_gen.go
  cp "$scratch/$file" "$scratch/original.go"
  cp "$here/pair_rates.go" "$here/effect_control.go" "$scratch/sim/core/"
  sed -i '/^func RegisterAllProcs() {/a\
    shared.NewSpellDataDamageProc(shared.SpellDataProc{TriggerSpellID: 17506, BuffSpellID: 17506, IsWeaponProc: true}, []shared.ItemVariant{{ItemID: 13408, ItemName: "Soul Breaker"}})\
    shared.NewSpellDataDamageProc(shared.SpellDataProc{TriggerSpellID: 18656, BuffSpellID: 18656, IsWeaponProc: true}, []shared.ItemVariant{{ItemID: 14576, ItemName: "Ebon Hilt of Marduk"}})' "$scratch/$file"
  sed -i '/^[[:space:]]*sim.RegisterAll()$/i core.InstallPairRates()' "$scratch/cmd/gildra-probe/main.go"
  (cd "$scratch" && CGO_ENABLED=0 go build -trimpath -buildvcs=false -tags=with_db -o bundle/score-pair ./cmd/gildra-probe)
  if [ "$auction" = true ]; then
    sh "$here/build-auction.sh" "$scratch"
    cp "$scratch/LICENSE" "$scratch/bundle/LICENSE"
    printf '%s\n' "$revision" > "$scratch/bundle/WOWSIMS-REVISION"
    mv "$scratch/bundle" "$dest"
    exit 0
  fi
  sed -i '/^[[:space:]]*sim.RegisterAll()$/a core.InstallEffectControls()' "$scratch/cmd/gildra-probe/main.go"
  (cd "$scratch" && CGO_ENABLED=0 go build -trimpath -buildvcs=false -tags=with_db -o bundle/score-pair-effect ./cmd/gildra-probe)
  if [ "$3" = --pair-batch-control ] || [ "$3" = --pair-eye-control ]; then
    cp "$here/opportunities.go" "$scratch/cmd/gildra-probe/"
    sed -i '/scores = result.GetRaidMetrics()/i opportunities(result)' "$scratch/cmd/gildra-probe/main.go"
    (cd "$scratch" && git apply --unidiff-zero "$here/opportunities.patch" &&
      CGO_ENABLED=0 go build -trimpath -buildvcs=false -tags=with_db -o bundle/score-opportunities ./cmd/gildra-probe &&
      git apply --unidiff-zero -R "$here/opportunities.patch")
    rm "$scratch/cmd/gildra-probe/opportunities.go"
    sed -i '/^opportunities(result)$/d' "$scratch/cmd/gildra-probe/main.go"
    cp "$here/batch_control.go" "$scratch/cmd/gildra-probe/"
    sed -i '/scores = result.GetRaidMetrics()/i batchControl(result)' "$scratch/cmd/gildra-probe/main.go"
    (cd "$scratch" && CGO_ENABLED=0 go build -trimpath -buildvcs=false -tags=with_db -o bundle/score-pair-batch ./cmd/gildra-probe)
    rm "$scratch/cmd/gildra-probe/batch_control.go"
    sed -i '/^batchControl(result)$/d' "$scratch/cmd/gildra-probe/main.go"
  fi
  cp "$here/incoming_control.go" "$scratch/cmd/gildra-probe/"
  sed -i '/scores = result.GetRaidMetrics()/i incomingControl(result)' "$scratch/cmd/gildra-probe/main.go"
  (cd "$scratch" && CGO_ENABLED=0 go build -trimpath -buildvcs=false -tags=with_db -o bundle/score-pair-defense ./cmd/gildra-probe)
  rm "$scratch/cmd/gildra-probe/incoming_control.go"
  sed 's/^func main() {/func scoreStream() {/' "$here/score.go" > "$scratch/cmd/gildra-probe/main.go"
  sed '/^[[:space:]]*sim.RegisterAll()$/i core.InstallPairRates()' "$here/set_delta.go" > "$scratch/cmd/gildra-probe/set_delta.go"
  cat > "$scratch/sim/core/gear_control.go" <<'GO'
package core
func (e *Equipment) GearControlBonuses() SetBonusCollection { return e.getSetBonuses() }
GO
  (cd "$scratch" && CGO_ENABLED=0 go build -trimpath -buildvcs=false -tags=with_db -o bundle/set-delta-pair ./cmd/gildra-probe)
  rm "$scratch/cmd/gildra-probe/set_delta.go" "$scratch/sim/core/gear_control.go"
  if [ "$3" = --pair-rod-control ]; then
    data=sim/core/spelldata/spells_auto_gen.go
    cp "$scratch/$data" "$scratch/spells.orig"
    sed -i '/{ID: 1302190, Name: "Demonic Energy"/s/RefIDs:/RPPM: 2, RefIDs:/' "$scratch/$data"
    cp "$here/rod.go" "$scratch/sim/common/forever/"
    sed -i 's/^func scoreStream() {/func main() {/' "$scratch/cmd/gildra-probe/main.go"
    (cd "$scratch" && CGO_ENABLED=0 go build -trimpath -buildvcs=false -tags=with_db -o bundle/score-rod-full ./cmd/gildra-probe)
    cp "$here/mana_control.go" "$scratch/cmd/gildra-probe/"
    sed -i '/scores = result.GetRaidMetrics()/i manaControl(result,18321)' "$scratch/cmd/gildra-probe/main.go"
    sed -i '/^[[:space:]]*sim.RegisterAll()$/a\	 core.InstallEffectControls()' "$scratch/cmd/gildra-probe/main.go"
    (cd "$scratch" && CGO_ENABLED=0 go build -trimpath -buildvcs=false -tags=with_db -o bundle/score-rod ./cmd/gildra-probe)
    rm "$scratch/cmd/gildra-probe/mana_control.go" "$scratch/sim/common/forever/rod.go"
    mv "$scratch/spells.orig" "$scratch/$data"
  fi
  if [ "$3" = --pair-eye-control ]; then
    rm "$scratch/sim/common/forever/murloc_eye.go"
  fi
  mv "$scratch/original.go" "$scratch/$file"
  rm "$scratch/sim/core/pair_rates.go" "$scratch/sim/core/effect_control.go"
fi
# Build a separate one-shot comparator. Keep the primary scorer unchanged.
rm -f "$scratch/cmd/gildra-probe/set_control.go"
sed 's/^func main() {/func scoreStream() {/' "$here/score.go" > "$scratch/cmd/gildra-probe/main.go"
cp "$here/set_delta.go" "$scratch/cmd/gildra-probe/"
cat > "$scratch/sim/core/gear_control.go" <<'GO'
package core
func (e *Equipment) GearControlBonuses() SetBonusCollection { return e.getSetBonuses() }
GO
(cd "$scratch" && CGO_ENABLED=0 go build -trimpath -buildvcs=false -tags=with_db -o bundle/set-delta ./cmd/gildra-probe)
cp "$scratch/LICENSE" "$scratch/bundle/LICENSE"
printf '%s\n' "$revision" > "$scratch/bundle/WOWSIMS-REVISION"
mv "$scratch/bundle" "$dest"
