// Offline probe only. Use a fresh ID without the item's registered handler
// or effect metadata. Preserve scaling, set identity and ordinary stats.
package core

import "fmt"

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
	}
}
