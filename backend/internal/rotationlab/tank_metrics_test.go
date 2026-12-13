package rotationlab

import (
	"bytes"
	"fmt"
	"math"
	"slices"
	"strings"
	"testing"
)

func TestTankReportRetainsEvidenceWithoutTimelineCharts(t *testing.T) {
	for _, mode := range []string{"magic", "melee", "mixed"} {
		input := nativeGearInput(t)
		input.tankProfile = mode
		args := (&SimCEngine{iterations: 750}).arguments(input, "out", "armory")
		for _, required := range []string{"report_details=1", "json=out,version=2,full_states=0", "buff_uptime_timeline=0", "buff_stack_uptime_timeline=0"} {
			if !slices.Contains(args, required) {
				t.Fatalf("%s missing %s", mode, required)
			}
		}
	}
}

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

func TestMixedTankProfile(t *testing.T) {
	input := nativeGearInput(t)
	input.tankProfile = "mixed"
	args := (&SimCEngine{iterations: 750}).arguments(input, "out", "armory")
	if !slices.Contains(args, "actions=auto_attack,damage=275000,attack_speed=2/spell_nuke,damage=375000,cooldown=4") || tankActions("other") != "" {
		t.Fatal(args)
	}
	const melee = `{"name":"melee_main_hand_QA","total_amount":{"mean":40000},"actual_amount":{"mean":7000}}`
	const spell = `{"name":"spell_nuke_QA","total_amount":{"mean":40000},"actual_amount":{"mean":2200}}`
	read := func(actions, mode string) (*TankMetrics, error) {
		payload := fmt.Sprintf(`{"sim":{"targets":[{"name":"GearTest","stats":[%s]}],"players":[{"role":"tank","stats":[{"name":"stagger","actual_amount":{"mean":1000}}],"collected_data":{"fight_length":{"count":749,"mean":120},"dtps":{"mean":10200,"count":749}}}]}}`, actions)
		return readTankMetrics([]byte(payload), mode, nil)
	}
	for _, actions := range []string{melee + "," + spell, spell + "," + melee} {
		if row, err := read(actions, "mixed"); err != nil || row.DTPS != 85 || row.Profile != "mixed" {
			t.Fatal(row, err)
		}
		for _, mode := range []string{"melee", "magic"} {
			if _, err := read(actions, mode); err == nil {
				t.Fatal(mode)
			}
		}
	}
	for _, actions := range []string{melee, spell, "", melee + "," + spell + "," + spell,
		melee + "," + strings.Replace(spell, "spell_nuke", "melee_main_hand", 1),
		melee + "," + strings.Replace(spell, "spell_nuke", "unknown", 1),
		melee + "," + strings.Replace(spell, "40000", "0", 1),
		melee + "," + strings.Replace(spell, "2200", "2201", 1)} {
		if _, err := read(actions, "mixed"); err == nil {
			t.Fatal(actions)
		}
	}
}

func TestTankSamplingStreams(t *testing.T) {
	for _, seed := range []string{"31459", "739391", "2471101", "3241701", "5187329"} {
		input := nativeGearInput(t)
		input.tankProfile = "mixed"
		input.tankSeed = seed
		args := (&SimCEngine{iterations: 750}).arguments(input, "out", "armory")
		if !validTankSeed(seed) || !slices.Contains(args, "seed="+seed) {
			t.Fatal(args)
		}
	}
	for _, seed := range []string{"", "0", "-1", "31459\n", "31459,threads=8", "123456"} {
		if validTankSeed(seed) {
			t.Fatal(seed)
		}
	}
}
