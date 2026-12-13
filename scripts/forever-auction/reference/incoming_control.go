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
	var casts, hits, misses, crits int32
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
			id := a.GetId().GetSpellId()
			if a.GetId().GetItemId() == 22321 {
				id = 27655
			} else if a.GetId().GetItemId() == 18383 {
				id = 1302247
			}
			if id == 1302247 {
				damage[id] += t.GetDamage()
			}
			if id == 27655 {
				damage[id] += t.GetDamage()
				casts += t.GetCasts()
				hits += t.GetHits()
				misses += t.GetMisses()
				crits += t.GetCrits()
			}
			switch id := a.GetId().GetSpellId(); id {
			case 15438, 1302193, 1308777, 1300782, 27860, 1293539, 17496, 1295065, 21952, 1292039, 1292670, 1291698:
				if t.GetDamage() > 0 {
					damage[id] += t.GetDamage()
				}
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
		"casts": casts, "hits": hits, "misses": misses, "crits": crits, "taken": p.GetDtps().GetAvg(), "enemyDamage": enemyDamage, "blocks": blocks,
		"damage": damage, "mana": mana, "procs": procs,
	}); err != nil {
		panic(err)
	}
}
