// Offline probe only. No player names, gear exports or combat logs leave this process.
package main

import (
	"encoding/json"
	"os"

	"github.com/wowsims/forever/sim/core/proto"
)

func incomingControl(result *proto.RaidSimResult) {
	p := result.GetRaidMetrics().GetParties()[0].GetPlayers()[0]
	damage := map[int32]float64{}
	mana := 0.0
	var procs int32
	// Damage taken can include self damage. Inspect the encounter side directly.
	enemyDamage := 0.0
	var blocks int32
	for _, target := range result.GetEncounterMetrics().GetTargets() {
		for _, action := range target.GetActions() {
			for _, hit := range action.GetTargets() {
				enemyDamage += hit.GetDamage()
				blocks += hit.GetBlocks() + hit.GetBlockedCrits() + hit.GetGlanceBlocks()
			}
		}
	}
	for _, a := range p.GetActions() {
		for _, t := range a.GetTargets() {
			if id := a.GetId().GetSpellId(); (id == 15438 || id == 1302193 || id == 1308777 || id == 1300782 || id == 27860) && t.GetDamage() > 0 {
				damage[a.GetId().GetSpellId()] += t.GetDamage()
			}
		}
	}
	for _, r := range p.GetResources() {
		if r.GetId().GetItemId() == 274651 && r.GetGain() > 0 {
			mana += r.GetGain()
			procs += r.GetEvents()
		}
	}
	if err := json.NewEncoder(os.Stderr).Encode(map[string]any{
		"taken": p.GetDtps().GetAvg(), "enemyDamage": enemyDamage, "blocks": blocks,
		"damage": damage, "mana": mana, "procs": procs,
	}); err != nil {
		panic(err)
	}
}
