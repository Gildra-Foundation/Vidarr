package rotationlab

import (
	"bytes"
	"fmt"
	"math"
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

func TestPerFightTankRates(t *testing.T) {
	a, b, c := 0., 6., 12.
	mean, se, err := tankRateStats([]*float64{&a, &b, &c}, 3)
	if err != nil || mean != 6 || math.Abs(se-math.Sqrt(12)) > 1e-8 {
		t.Fatal(mean, se, err)
	}
	for _, bad := range []*float64{nil, ptrRate(-1), ptrRate(math.NaN()), ptrRate(math.Inf(1))} {
		if _, _, err := tankRateStats([]*float64{bad, &a}, 2); err == nil {
			t.Fatal("invalid rate")
		}
	}
	if _, _, err := tankRateStats([]*float64{&b, &c}, 3); err == nil {
		t.Fatal("missing sample")
	}
	payload := []byte(`{"sim":{"targets":[{"name":"GearTest","stats":[{"name":"spell_nuke_test","total_amount":{"mean":40000},"actual_amount":{"mean":10200}}]}],"players":[{"role":"tank","collected_data":{"fight_length":{"count":2,"mean":120},"dtps":{"mean":10200,"count":2},"gildra_tank_rates_v1":[80,90]}}]}}`)
	row, err := readTankMetrics(payload, "magic", nil)
	if err != nil || row.DTPS != 85 || row.DTPSStandardError == nil || *row.DTPSStandardError != 5 {
		t.Fatal(row, err)
	}
	changed := bytes.Replace(payload, []byte("[80,90]"), []byte("[80,100]"), 1)
	if _, err := readTankMetrics(changed, "magic", nil); err == nil {
		t.Fatal("accepted inconsistent combat samples")
	}
	shortened := bytes.Replace(changed, []byte(`"dtps":`), []byte(`"deaths":{"count":1},"dtps":`), 1)
	row, err = readTankMetrics(shortened, "magic", nil)
	if err != nil || row.DTPS != 90 || *row.DTPSStandardError != 10 {
		t.Fatal(row, err)
	}
}
func ptrRate(v float64) *float64 { return &v }
