// Offline probe only. Use a fresh ID without the item's registered handler
// or effect metadata. Preserve scaling, set identity and ordinary stats.
package core

import (
	"fmt"

	"github.com/wowsims/forever/sim/core/proto"
)

func InstallEffectControls() {
	dbMu.Lock()
	defer dbMu.Unlock()
	var ids []int32
	for id, item := range itemsByID {
		if id > 0 && id < 1000000 && len(item.ItemEffects) > 0 {
			ids = append(ids, id)
		}
	}
	for _, id := range ids {
		item := itemsByID[id]
		clone := id + 82000000
		if _, taken := itemsByID[clone]; taken || HasItemEffect(clone) {
			panic(fmt.Sprintf("effect control collision for %d", id))
		}
		item.ID = clone
		item.ItemEffects = nil
		itemsByID[clone] = item
		// Pair two proc-free copies to isolate Stoneshatter's ranged hit.
		if id == 18388 {
			hit := proto.PseudoStat_PseudoStatRangedHitPercent
			item.ID = id + 83000000
			if _, taken := itemsByID[item.ID]; taken || HasItemEffect(item.ID) ||
				len(item.PseudoStats) <= int(hit) || item.PseudoStats[hit] != 1 {
				panic("unexpected Stoneshatter control")
			}
			item.PseudoStats = append([]float64(nil), item.PseudoStats...)
			item.PseudoStats[hit] = 0
			itemsByID[item.ID] = item
		}
	}
}
