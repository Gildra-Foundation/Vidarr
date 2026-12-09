// Offline negative controls only. Never linked into the DEV search scorer.
package main

import (
	"fmt"
	"os"

	"github.com/wowsims/forever/sim/core"
)

// Keep the same IDs, gear, stats, effects, and other threshold callbacks.
// The runner starts a fresh process for every set and checks restored samples.
func disablePair() {
	var id int32
	switch os.Getenv("WOWSIMS_CONTROL_SET") {
	case "122":
		id = 122
	case "143":
		id = 143
	case "162":
		id = 162
	default:
		panic("choose a reviewed two-piece control")
	}
	found := 0
	for _, set := range core.ItemSets() {
		if set.ID == id && set.Bonuses[2] != nil {
			delete(set.Bonuses, 2)
			found++
		}
	}
	if found != 1 {
		panic(fmt.Sprintf("expected one registered two-piece effect, got %d", found))
	}
}
