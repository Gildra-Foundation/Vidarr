package rotationlab

import (
	"context"
	"encoding/json"
	"os"
	"testing"
	"time"
)

// Synthetic level-90 Armory input. The starter code comes from SimC's
// load_default_talents for 1473 in the M16 control.
func augmentationArmory(t *testing.T) SimulationInput {
	in := nativeGearInput(t)
	in.Spec = "augmentation-evoker"
	in.Precision = auctionCandidatePrecision
	in.TalentLoadout = "CEcBAAAAAAAAAAAAAAAAAAAAAMmZGmZmZsMYmZZmZMMDAAAAAYAAYmZGMDzQNzMzMAAAAwMDMzsMmZgZ2GAAAAAEwYGAYYA"
	in.Armory.Profile = json.RawMessage(`{"name":"AugmentControl","level":90,"character_class":{"id":13},"race":{"id":70},"realm":{"name":"Control"},"active_spec":{"id":1473},"specializations":{"href":"local"},"equipment":{"href":"local"}}`)
	in.Armory.Specializations = json.RawMessage(`{"active_specialization":{"id":1473},"specializations":[{"specialization":{"id":1473},"loadouts":[{"is_active":true,"selected_class_talents":[],"selected_spec_talents":[],"talent_loadout_code":"` + in.TalentLoadout + `"}]}]}`)
	in.Armory.Equipment = json.RawMessage(`{"equipped_items":[{"slot":{"type":"MAIN_HAND"},"item":{"id":249283}},{"slot":{"type":"OFF_HAND"},"item":{"id":249276}},{"slot":{"type":"FINGER_1"},"item":{"id":249919}},{"slot":{"type":"FINGER_2"},"item":{"id":249920}}]}`)
	return in
}

func TestAugmentationAuctionSimC(t *testing.T) {
	binary := os.Getenv("GILDRA_ROTATION_SIMC")
	if binary == "" {
		t.Skip("requires native SimC")
	}
	e := SimCEngine{binary: binary, auctionBinary: binary, iterations: 100, timeout: 30 * time.Second, limit: make(chan struct{}, 1)}
	in := augmentationArmory(t)
	ctx := context.Background()
	gear := func(id int) []GearChange {
		return []GearChange{{Slot: "finger1", ItemID: 159459, BonusIDs: []int{12854, 13750}, GemIDs: []int{id}, EnchantID: 7967}}
	}
	candidates := []batchCandidate{{GearChanges: gear(240890)}, {GearChanges: gear(240906)}}
	for _, targets := range []int{1, 5} {
		in.Targets = targets
		if targets > 1 {
			in.Scenario = "aoe"
		}
		var expected []SimulationResult
		for _, candidate := range candidates {
			single := in
			single.GearChanges = candidate.GearChanges
			score, err := e.Simulate(ctx, single)
			if err != nil {
				t.Fatal(err)
			}
			if score.DPSMean <= 0 || score.Iterations != 100 {
				t.Fatal("missing individual DPS")
			}
			expected = append(expected, score)
		}
		for _, mixed := range []bool{false, true} {
			rows, err := e.SimulateBatch(ctx, simulationBatch{Base: in, Candidates: candidates, MixedSlots: mixed})
			if err != nil || len(rows) != len(expected) {
				t.Fatalf("batch failed: %v", err)
			}
			for i, row := range rows {
				t.Logf("targets=%d mixed=%t row=%d DPS=%.4f solo=%.4f", targets, mixed, i, row.DPSMean, expected[i].DPSMean)
				if row.DPSMean != expected[i].DPSMean || row.DPSError != expected[i].DPSError {
					t.Fatal("profileset measured a different actor or sample")
				}
			}
		}
	}
}

func TestAugmentationRosterBoundary(t *testing.T) {
	talents, empty := "starter", ""
	main := simcActorIdentity{Specialization: "Augmentation Evoker", Race: "dracthyr_horde", Talents: &talents, Level: 90, Role: "spell"}
	roster := []simcActorIdentity{main}
	for _, ally := range augmentationRaid {
		roster = append(roster, simcActorIdentity{Name: ally.name, Specialization: "Unknown", Race: "none", Talents: &empty, Level: 90, Role: ally.role})
	}
	valid := func(spec string, players []simcActorIdentity) bool {
		return validAuctionActors(spec, len(players), func(i int) simcActorIdentity { return players[i] })
	}
	spec := "augmentation-evoker"
	if !valid(spec, roster) || valid("devastation-evoker", roster) || valid(spec, roster[:8]) || valid(spec, append(roster, main)) {
		t.Fatal("wrong actor count accepted")
	}
	for _, change := range []func([]simcActorIdentity){
		func(r []simcActorIdentity) { r[0], r[2] = r[2], r[0] },
		func(r []simcActorIdentity) { r[0].Specialization = "Devastation Evoker" },
		func(r []simcActorIdentity) { r[1] = main },
		func(r []simcActorIdentity) { r[1] = r[2] },
		func(r []simcActorIdentity) { r[1].Talents = nil },
		func(r []simcActorIdentity) { r[1].Race = "human" },
		func(r []simcActorIdentity) { r[1].Role = "tank" },
	} {
		changed := append([]simcActorIdentity{}, roster...)
		change(changed)
		if valid(spec, changed) {
			t.Fatal("ambiguous actor identity")
		}
	}
}
