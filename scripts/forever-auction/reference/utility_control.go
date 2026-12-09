// Offline only. Make otherwise identical items with no effect metadata and
// no original ID, so a hardcoded special case cannot follow the clone.
package core

import "fmt"

func InstallUtilityControls() {
	controls := map[int32]int32{
		1155: 1292652, 2280: 1292546, 3748: 1292150, 6319: 1292149, 9452: 11789,
		10776: 1293819, 10837: 1300001, 11726: 1292574, 12556: 1300925, 13385: 1293068,
		17739: 1294786, 18313: 1292149, 18345: 19786, 18425: 1302346, 18722: 7219,
		22257: 1300755, 273457: 1292222, 273645: 1292268, 274042: 1293068,
	}
	dbMu.Lock()
	defer dbMu.Unlock()
	for id, spell := range controls {
		item, ok := itemsByID[id]
		clone := id + 80000000
		_, taken := itemsByID[clone]
		if !ok || taken || HasItemEffect(id) || HasItemEffect(clone) || len(item.ItemEffects) != 1 || item.ItemEffects[0].GetBuffId() != spell {
			panic(fmt.Sprintf("unverified control for %d", id))
		}
		item.ID = clone
		item.ItemEffects = nil
		itemsByID[clone] = item
	}
}
