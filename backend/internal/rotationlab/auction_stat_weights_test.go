package rotationlab

import (
	"context"
	"encoding/json"
	"os"
	"strings"
	"testing"
)

func TestAuctionStatProfiles(t *testing.T) {
	expected := map[string]string{
		"strength":  "frost-death-knight unholy-death-knight retribution-paladin arms-warrior fury-warrior",
		"agility":   "havoc-demon-hunter feral-druid beast-mastery-hunter marksmanship-hunter survival-hunter windwalker-monk assassination-rogue outlaw-rogue subtlety-rogue enhancement-shaman",
		"intellect": "devourer-demon-hunter balance-druid devastation-evoker arcane-mage fire-mage frost-mage shadow-priest elemental-shaman affliction-warlock demonology-warlock destruction-warlock",
	}
	seen := map[string]bool{}
	for primary, names := range expected {
		for _, spec := range strings.Fields(names) {
			if auctionPrimary(spec) != primary {
				t.Errorf("%s expected %s", spec, primary)
			}
			seen[spec] = true
		}
	}
	for spec := range supportedSpecs {
		if !seen[spec] && auctionPrimary(spec) != "" {
			t.Errorf("unexpected %s", spec)
		}
	}
	if len(seen) != 26 {
		t.Fatal(len(seen))
	}
}

func TestDirectionalAuctionWeights(t *testing.T) {
	axes, rows := auctionStatProbes("agility")
	if len(rows) != 17 || len(rows[0].ownedLines) != 0 || rows[1].ownedLines[0] != "enchant_agility=-150" || rows[10].ownedLines[0] != "enchant_versatility_rating=150" {
		t.Fatal(rows)
	}
	values := make([]batchMeasurement, len(rows))
	values[0].DPSMean = 1000
	for i := range axes {
		values[1+i*2].DPSMean = 700
		values[2+i*2].DPSMean = 1000
	}
	for k := 11; k < len(rows); k++ {
		values[k].DPSMean = 1000 + float64(k)
	}
	w := auctionMarginals("feral-druid", axes, values)
	if len(w.PairResiduals) != 6 || w.PairResiduals["haste_rating+mastery_rating"] != 14 || rows[14].ownedLines[0] != "enchant_haste_rating=150" || rows[14].ownedLines[1] != "enchant_mastery_rating=150" {
		t.Fatal(w)
	}
	for _, axis := range axes {
		if w.Slopes[axis] != [2]float64{2, 0} {
			t.Fatal(w)
		}
	}
}

func TestAuctionWeightsNativeArmory(t *testing.T) {
	path, binary := os.Getenv("GILDRA_WEIGHTS_ARMORY"), os.Getenv("GILDRA_WEIGHTS_SIMC")
	if path == "" || binary == "" {
		t.Skip("requires private armory fixture and pinned SimC")
	}
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	var input SimulationInput
	if err = json.Unmarshal(raw, &input); err != nil {
		t.Fatal(err)
	}
	replacement := input.GearChange
	input.GearChange = nil
	input.GearChanges = nil
	input.Precision = auctionCandidatePrecision
	input.ActionListMode = ActionListModeNative
	engine, err := NewSimCEngine(binary, "", 100)
	if err != nil {
		t.Fatal(err)
	}
	for _, encounter := range []struct {
		scenario        string
		length, targets int
	}{{"single-target", 120, 1}, {"single-target", 60, 1}, {"aoe", 60, 5}, {"execute", 90, 1}, {"single-target", 300, 1}} {
		input.Scenario, input.FightLengthSeconds, input.Targets = encounter.scenario, encounter.length, encounter.targets
		input.auctionWeights = false
		plain, err := engine.Simulate(context.Background(), input)
		if err != nil {
			t.Fatal(err)
		}
		input.auctionWeights = true
		measured, err := engine.Simulate(context.Background(), input)
		if err != nil {
			t.Fatal(err)
		}
		if measured.AuctionWeights == nil || len(measured.AuctionWeights.PairResiduals) != 6 || len(measured.AuctionWeights.Slopes) != 5 || plain.DPSMean != measured.DPSMean || plain.DPSError != measured.DPSError || plain.AuctionWeights != nil {
			t.Fatal("calibration missing or baseline changed")
		}
		if encounter.length != 120 && measured.AuctionWeights.RatingOrigin != nil {
			t.Fatal("unvalidated encounter returned a rating curve")
		}
		if encounter.length == 120 && os.Getenv("GILDRA_EXPECT_RATINGS") == "1" && measured.AuctionWeights.RatingOrigin == nil {
			t.Fatal("missing verified rating origin")
		}
		t.Logf("%s %v %v", input.Spec, encounter, measured.AuctionWeights.Slopes)
	}
	if replacement != nil {
		input.GearChanges = []GearChange{*replacement}
		input.Scenario, input.FightLengthSeconds, input.Targets = "single-target", 60, 1
		input.auctionWeights = false
		plain, err := engine.Simulate(context.Background(), input)
		if err != nil {
			t.Fatal(err)
		}
		input.auctionWeights = true
		leader, err := engine.Simulate(context.Background(), input)
		if err != nil || leader.AuctionWeights == nil || leader.DPSMean != plain.DPSMean || leader.DPSError != plain.DPSError {
			t.Fatalf("leader calibration changed the measured swap: %v", err)
		}
	}
}

func TestAuctionRatingOrigin(t *testing.T) {
	input := SimulationInput{Spec: "fury-warrior", Scenario: "single-target", Targets: 1, FightLengthSeconds: 120}
	raw := `{"version":"1210-01","git_revision":"18428cd","sim":{"players":[{"level":90,"collected_data":{"buffed_stats":{"stats":{"crit_rating":1007,"haste_rating":1167,"mastery_rating":1183,"versatility_rating":262}}}}]}}`
	want := [4]float64{1007, 1167, 1183, 262}
	for _, spec := range []string{"fury-warrior", "fire-mage", "shadow-priest"} {
		input.Spec = spec
		if got := auctionRatingOrigin(input, []byte(raw)); got == nil || *got != want {
			t.Fatalf("%s origin %v", spec, got)
		}
	}
	for _, bad := range []string{"{}", strings.Replace(raw, "18428cd", "different", 1), strings.Replace(raw, "90", "89", 1), strings.Replace(raw, "1183", "-1", 1), strings.Replace(raw, "crit_rating", "crit_pct", 1)} {
		if auctionRatingOrigin(input, []byte(bad)) != nil {
			t.Fatal("unverified rating origin")
		}
	}
	input.Spec = "outlaw-rogue"
	if auctionRatingOrigin(input, []byte(raw)) != nil {
		t.Fatal("untested specialization")
	}
	input.Spec = "fury-warrior"
	input.Targets = 3
	if auctionRatingOrigin(input, []byte(raw)) != nil {
		t.Fatal("different encounter")
	}
}
