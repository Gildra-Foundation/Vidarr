// Offline trigger audit. Never expose player names, gear or request data.
package main

import (
	"encoding/json"
	"github.com/wowsims/forever/sim/core"
	"github.com/wowsims/forever/sim/core/proto"
	"os"
)

func opportunities(result *proto.RaidSimResult) {
	p := result.GetRaidMetrics().GetParties()[0].GetPlayers()[0]
	var pets []float64
	for _, pet := range p.GetPets() {
		pets = append(pets, pet.GetDps().GetAvg())
	}
	_ = json.NewEncoder(os.Stderr).Encode(map[string]any{
		"complete": core.ProbeComplete.Swap(0), "harmful": core.ProbeHarmful.Swap(0),
		"taken": core.ProbeTaken.Swap(0), "pets": pets,
	})
}
