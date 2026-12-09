// Offline probe only. Install separate copies while preserving the original
// base stats and scaling rows for every request in the same process.
package core

import (
	"fmt"

	"github.com/wowsims/forever/sim/core/proto"
	pb "google.golang.org/protobuf/proto"
)

func InstallSkillControls() {
	pseudo := map[int32]proto.PseudoStat{
		9414:   proto.PseudoStat_PseudoStatFeralCombatSkill,
		280016: proto.PseudoStat_PseudoStatFeralCombatSkill,
		13255:  proto.PseudoStat_PseudoStatRangedHitPercent,
		17754:  proto.PseudoStat_PseudoStatRangedHitPercent,
		22207:  proto.PseudoStat_PseudoStatRangedHitPercent,
	}
	skills := map[int32]proto.WeaponSkill{
		18505:  proto.WeaponSkill_WeaponSkillDaggers,
		18392:  proto.WeaponSkill_WeaponSkillDaggers,
		280026: proto.WeaponSkill_WeaponSkillBows,
		280068: proto.WeaponSkill_WeaponSkillFistWeapons,
	}
	dbMu.Lock()
	defer dbMu.Unlock()
	for _, id := range []int32{9414, 280016, 17754, 22207, 18505, 280026, 280068, 18392, 13255} {
		original, ok := itemsByID[id]
		clone := id + 81000000
		_, taken := itemsByID[clone]
		if !ok || taken || HasItemEffect(id) || HasItemEffect(clone) || len(original.ItemEffects) != 0 ||
			original.SetID != 0 || len(original.ScalingOptions) != 1 || original.ScalingOptions[0] == nil {
			panic(fmt.Sprintf("unexpected skill control item %d", id))
		}
		item := original
		item.ID = clone
		scaling := pb.Clone(original.ScalingOptions[0]).(*proto.ScalingItemProperties)
		item.ScalingOptions = map[int32]*proto.ScalingItemProperties{0: scaling}
		if ps, ok := pseudo[id]; ok {
			expected := float64(1)
			if id == 13255 {
				expected = 3
			}
			if len(scaling.WeaponSkills) != 0 || len(original.PseudoStats) <= int(ps) || original.PseudoStats[ps] != expected {
				panic(fmt.Sprintf("wrong pseudo stat for %d", id))
			}
			item.PseudoStats = append([]float64(nil), original.PseudoStats...)
			item.PseudoStats[ps] = 0
		} else {
			if len(scaling.WeaponSkills) != 1 || scaling.WeaponSkills[0].Skill != skills[id] || scaling.WeaponSkills[0].Value != 1 {
				panic(fmt.Sprintf("wrong skill for %d", id))
			}
			scaling.WeaponSkills = nil
		}
		itemsByID[clone] = item
	}
}
