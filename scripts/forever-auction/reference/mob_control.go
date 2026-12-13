// Offline negative control. This file is compiled only into score-no-mob.
package core

import (
	"os"
	"strconv"
)

// Run in a disposable process before the first simulation. Remove only the
// versus-creature stats for this ID. All ordinary fields and other items stay.
func DisableMobBonus() {
	id, err := strconv.ParseInt(os.Getenv("WOWSIMS_CONTROL_ITEM"), 10, 32)
	item, ok := itemsByID[int32(id)]
	if err != nil || id <= 0 || !ok || len(item.ScalingOptions[0].GetMobTypeStats()) != 1 {
		panic("expected one versus-creature control row")
	}
	item.ScalingOptions[0].MobTypeStats = nil
}
