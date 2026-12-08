package rotationlab

import (
	"slices"
	"testing"
)

func TestTankProfiles(t *testing.T) {
	for _, mode := range []string{"magic", "melee"} {
		input := nativeGearInput(t)
		input.tankProfile = mode
		args := (&SimCEngine{iterations: 750}).arguments(input, "out", "armory")
		if !slices.Contains(args, "role=tank") || !slices.Contains(args, "enemy=GearTest") {
			t.Fatal(args)
		}
		result, err := readTankMetrics([]byte(`{"sim":{"players":[{"role":"tank","collected_data":{"dtps":{"mean":85,"count":749},"hps":{"mean":10},"aps":{"mean":5}}}]}}`), mode)
		if err != nil || result.DTPS != 85 || result.Healing != 10 || result.Absorption != 5 {
			t.Fatal(result, err)
		}
	}
	if _, err := readTankMetrics([]byte(`{"sim":{"players":[{}]}}`), "magic"); err == nil {
		t.Fatal("accepted missing metrics")
	}
}
