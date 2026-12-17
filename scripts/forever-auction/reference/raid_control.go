// Offline only. Compare the same raid item with its target-specific stats removed.
package core

import (
	"github.com/wowsims/forever/sim/core/proto"
	pb "google.golang.org/protobuf/proto"
)

func InstallRaidControls() {
	dbMu.Lock()
	defer dbMu.Unlock()
	for _, id := range []int32{278614, 278659, 278668} {
		item := itemsByID[id]
		scaling := pb.Clone(item.ScalingOptions[0]).(*proto.ScalingItemProperties)
		if len(scaling.MobTypeStats) != 1 || HasItemEffect(id) {
			panic("invalid conditional raid control")
		}
		scaling.MobTypeStats = nil
		item.ScalingOptions = map[int32]*proto.ScalingItemProperties{0: scaling}
		itemsByID[id] = item
	}
}
