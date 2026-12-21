package rotationlab

import (
	"slices"
	"testing"
)

func TestSeasonSetControl(t *testing.T) {
	input := nativeGearInput(t)
	input.Precision = auctionCandidatePrecision
	engine := &SimCEngine{iterations: 750}
	normal := engine.arguments(input, "out", "armory")
	input.withoutSeasonSet = true
	probe := engine.arguments(input, "out", "armory")
	if len(probe) != len(normal)+1 || !slices.Contains(probe, "set_bonus=midnight_season_2_2pc=0/midnight_season_2_4pc=0") {
		t.Fatalf("unexpected set probe %v", probe)
	}
}
