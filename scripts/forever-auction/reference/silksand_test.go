package core

import (
	"testing"

	"github.com/wowsims/forever/sim/core/proto"
	"github.com/wowsims/forever/sim/core/stats"
)

// Exercise the actual database item with a character that can swing both hands.
func TestSilksandStar(t *testing.T) {
	character := func(id int32) *Character {
		_, c := NewWeaponTestSim(t, proto.Race_RaceUndead, WeaponTestSlots(WeaponTestSwordID, id, WeaponTestBowID), nil, nil)
		return c
	}
	bare, held, dual := character(0), character(15964), character(WeaponTestDaggerID)
	item := held.OffHand()
	if item.ID != 15964 || item.SwingSpeed != 2 || item.WeaponType != proto.WeaponType_WeaponTypeOffHand ||
		item.WeaponDamageMin != 0 || item.WeaponDamageMax != 0 || item.Stats[stats.Stamina] != 2 || item.Stats[stats.Spirit] != 9 {
		t.Fatalf("unexpected held item %+v", item)
	}
	if !held.HasOH() || held.HasOHWeapon() || held.WeaponFromOffHand().SwingSpeed != 0 || held.AutoAttacks.IsDualWielding {
		t.Fatal("held item counted as an attack")
	}
	if bare.HasOH() || !dual.HasOHWeapon() || dual.WeaponFromOffHand().SwingSpeed <= 0 || !dual.AutoAttacks.IsDualWielding {
		t.Fatal("invalid empty or attacking control")
	}
	for stat, want := range map[stats.Stat]float64{stats.Stamina: 2, stats.Spirit: 9} {
		if got := held.GetStat(stat) - bare.GetStat(stat); got != want {
			t.Fatalf("stat %v increased by %v, want %v", stat, got, want)
		}
	}
}
