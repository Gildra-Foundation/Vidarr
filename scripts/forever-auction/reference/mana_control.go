// Offline probe only. No player names, gear exports or combat logs leave this process.
package main

import (
	"encoding/json"
	"os"

	"github.com/wowsims/forever/sim/core/proto"
)

func manaControl(result *proto.RaidSimResult) {
	p := result.GetRaidMetrics().GetParties()[0].GetPlayers()[0]
	var events, casts int32
	var gain, actual float64
	for _, r := range p.GetResources() {
		if r.GetId().GetItemId() == 11819 {
			events += r.GetEvents()
			gain += r.GetGain()
			actual += r.GetActualGain()
		}
	}
	for _, a := range p.GetActions() {
		if a.GetId().GetItemId() == 11819 {
			for _, target := range a.GetTargets() {
				casts += target.GetCasts()
			}
		}
	}
	if err := json.NewEncoder(os.Stderr).Encode(map[string]any{
		"casts": casts, "events": events, "gain": gain, "actual": actual,
	}); err != nil {
		panic(err)
	}
}
