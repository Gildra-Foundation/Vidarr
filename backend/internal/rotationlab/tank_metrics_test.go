package rotationlab

import (
	"bytes"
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
		result, err := readTankMetrics(payload, mode, nil)
		stagger := bytes.Replace(payload, []byte(`"actual_amount":{"mean":10200}`), []byte(`"actual_amount":{"mean":9200}`), 1)
		if _, err := readTankMetrics(stagger, mode, nil); err == nil {
			t.Fatal("unexplained damage accepted")
		}
		stagger = bytes.Replace(stagger, []byte(`"role":"tank"`), []byte(`"role":"tank","stats":[{"name":"stagger","actual_amount":{"mean":1000}}]`), 1)
		if row, err := readTankMetrics(stagger, mode, nil); err != nil || row.DTPS != 85 {
			t.Fatal(row, err)
		}
		if _, err := readTankMetrics(payload, "unknown", nil); err == nil {
			t.Fatal("accepted incorrect attack")
		}
		if err != nil || result.DTPS != 85 || result.Healing != 10 || result.Absorption != 5 {
			t.Fatal(result, err)
		}
	}
	if _, err := readTankMetrics([]byte(`{"sim":{"players":[{}]}}`), "magic", nil); err == nil {
		t.Fatal("accepted missing metrics")
	}
}
