// Copied into the pinned sim/core package only for the offline comparison.
package core

import (
	"fmt"
	"math"
	"testing"

	"github.com/wowsims/forever/sim/core/stats"
)

func TestArcanaPiercing(t *testing.T) {
	attacker := Unit{Type: PlayerUnit, Level: 60, PseudoStats: stats.NewPseudoStats()}
	target := Unit{Type: EnemyUnit, Level: 63, PseudoStats: stats.NewPseudoStats()}
	for points := 0; points <= 8; points++ {
		attacker.stats[stats.SpellPiercing] = float64(points)
		for _, tc := range []struct {
			name  string
			tick  bool
			flags SpellFlag
		}{
			{"Fireball", false, 0}, {"Scorch", false, 0}, {"Fire Blast", false, 0},
			{"Fireball", true, 0}, {"Pyroblast", false, 0}, {"Pyroblast", true, SpellFlagFullResistanceTicks},
			{"Ignite", true, SpellFlagIgnoreResists},
		} {
			spell := &Spell{Unit: &attacker, SpellSchool: SpellSchoolFire, SchoolIndex: stats.SchoolIndexFire, Flags: tc.flags}
			a := target.averageResist(spell, &attacker, tc.tick)
			if spell.Flags.Matches(SpellFlagIgnoreResists) {
				a = 0
			}
			p := resistTenthsChances(math.Abs(a))
			if a > 0 || p[0]+p[1]+p[2] < 0.99999999999999 {
				t.Fatal("Outside first resistance interval")
			}
			fmt.Printf("ARCANA %d %q %t %.17g %.17g %.17g %.17g\n", points, tc.name, tc.tick, math.Abs(a), p[0], p[1], p[2])
		}
	}
}
