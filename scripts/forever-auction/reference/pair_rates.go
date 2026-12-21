// Optional DEV build. Use the two December effect rates with the existing engine.
package core

import (
	"github.com/wowsims/forever/sim/core/proto"
	pb "google.golang.org/protobuf/proto"
)

func InstallPairRates() {
	dbMu.Lock()
	defer dbMu.Unlock()
	for _, entry := range []struct {
		item, buff int32
		ppm        float64
	}{{13408, 17506, 1.85}, {14576, 18656, 1.95}} {
		item := itemsByID[entry.item]
		matched := 0
		item.ItemEffects = append([]*proto.ItemEffect(nil), item.ItemEffects...)
		for index, effect := range item.ItemEffects {
			if effect.GetBuffId() != entry.buff {
				continue
			}
			if effect.GetProc() == nil || effect.GetProc().GetProcRate() != nil {
				panic("unexpected existing proc rate")
			}
			replacement := pb.Clone(effect).(*proto.ItemEffect)
			replacement.GetProc().ProcRate = &proto.ProcEffect_Ppm{Ppm: entry.ppm}
			item.ItemEffects[index] = replacement
			matched++
		}
		if matched != 1 {
			panic("missing or duplicate effect")
		}
		itemsByID[entry.item] = item
	}
}
