// Offline check of spell rows. Ranges do not prove that a scripted trigger fires.
package main

import (
	"encoding/json"
	"github.com/wowsims/forever/sim/core/spelldata"
	"os"
)

func main() {
	out := map[int32]any{}
	for _, id := range []int32{6251, 9515, 11826, 11828, 11841, 17447, 17490, 17501} {
		spell := spelldata.MustFind(id)
		var effects []any
		for i := range spell.Effects {
			e := &spell.Effects[i]
			effects = append(effects, map[string]any{
				"index": e.Index, "type": e.Type.String(), "aura": e.Aura.String(), "misc": e.Misc,
				"trigger": e.TriggerID, "base": e.BaseValue(), "baseLevel": e.BaseLevel, "cap": e.MaxLevel,
				"periodMs": e.PeriodMs, "min60": e.MinAt(60), "max60": e.MaxAt(60), "mean60": e.MeanAt(60),
			})
		}
		out[id] = map[string]any{"castTimeMs": spell.CastTimeMs, "durationMs": spell.DurationMs, "effects": effects, "refs": spell.RefIDs}
	}
	if err := json.NewEncoder(os.Stdout).Encode(out); err != nil {
		panic(err)
	}
}
