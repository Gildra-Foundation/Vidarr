package rotationlab

import (
	"fmt"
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
		attack := map[string]string{"melee": "melee_main_hand_QA", "magic": "spell_nuke_QA"}[mode]
		payload := []byte(fmt.Sprintf(`{"sim":{"targets":[{"name":"GearTest","stats":[{"name":"%s","total_amount":{"mean":40000},"actual_amount":{"mean":10200}}]}],"players":[{"role":"tank","collected_data":{"fight_length":{"count":749,"mean":120},"dtps":{"mean":10200,"count":749},"hps":{"mean":10},"aps":{"mean":5}}}]}}`, attack))
		result, err := readTankMetrics(payload, mode)
		if _, err := readTankMetrics(payload, "unknown"); err == nil {
			t.Fatal("accepted incorrect attack")
		}
		if err != nil || result.DTPS != 85 || result.Healing != 10 || result.Absorption != 5 {
			t.Fatal(result, err)
		}
	}
	if _, err := readTankMetrics([]byte(`{"sim":{"players":[{}]}}`), "magic"); err == nil {
		t.Fatal("accepted missing metrics")
	}
}
