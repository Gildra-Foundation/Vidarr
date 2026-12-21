// Offline event counters for the seven effects with measured score changes.
package main

import (
	"encoding/json"
	"github.com/wowsims/forever/sim/core/proto"
	"os"
)

func batchControl(result *proto.RaidSimResult) {
	player := result.GetRaidMetrics().GetParties()[0].GetPlayers()[0]
	tracked := func(id *proto.ActionID) bool {
		switch id.GetItemId() {
		case 13353, 273840, 11750, 13937, 17780, 22268, 274609, 280032, 280071:
			return true
		}
		switch id.GetSpellId() {
		case 17490, 1292674, 1292675, 1300781, 1300782, 18264, 21978, 27860, 1318930, 1318931, 1295039, 1311505, 1315996, 1315878:
			return true
		}
		return false
	}
	events := map[string]any{}
	// A registered guardian can remain idle for the entire fight.
	// Keep its damage and attack table separate from the owner's.
	for _, pet := range player.GetPets() {
		if pet.GetName() == "Summoned Skeleton" {
			events["skeleton"] = pet.GetActions()
			events["skeletonDps"] = pet.GetDps().GetAvg()
		}
	}
	var actions, auras, resources []any
	for _, a := range player.GetActions() {
		if tracked(a.GetId()) {
			actions = append(actions, a)
		}
	}
	for _, a := range player.GetAuras() {
		if tracked(a.GetId()) {
			auras = append(auras, []any{a.GetId(), a.GetUptimeSecondsAvg(), a.GetProcsAvg()})
		}
	}
	for _, r := range player.GetResources() {
		if tracked(r.GetId()) {
			resources = append(resources, []any{r.GetId(), r.GetEvents(), r.GetGain()})
		}
	}
	events["actions"], events["auras"], events["resources"] = actions, auras, resources
	if err := json.NewEncoder(os.Stderr).Encode(events); err != nil {
		panic(err)
	}
}
