package rotationlab

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"testing"
	"time"
)

type auctionArmoryControl struct {
	Spec      string          `json:"spec"`
	ID        int             `json:"id"`
	ClassID   int             `json:"classId"`
	Race      int             `json:"race"`
	Talents   string          `json:"talents"`
	Equipment json.RawMessage `json:"equipment"`
}

func auctionArmoryControls(t *testing.T) []auctionArmoryControl {
	t.Helper()
	fixture := os.Getenv("GILDRA_AUCTION_ARMORY_CONTROLS")
	if fixture == "" {
		t.Skip("generate the M16 controls with retail_search.armory_controls")
	}
	data, err := os.ReadFile(fixture)
	if err != nil {
		t.Fatal(err)
	}
	var controls []auctionArmoryControl
	if err = json.Unmarshal(data, &controls); err != nil || len(controls) != 38 {
		t.Fatalf("invalid controls %d: %v", len(controls), err)
	}
	seen := map[string]bool{}
	for _, row := range controls {
		ref, known := supportedSpecs[row.Spec]
		if !known || seen[row.Spec] || row.Talents == "" || (ref.Role == "heal" && healerDamageModels[row.Spec].actor == "") {
			t.Fatalf("invalid control: %s", row.Spec)
		}
		seen[row.Spec] = true
	}
	return controls
}

func TestAuctionRoleSimC(t *testing.T) {
	binary := os.Getenv("GILDRA_ROTATION_SIMC")
	if binary == "" {
		t.Skip("requires native SimC")
	}
	for _, row := range auctionArmoryControls(t) {
		row := row
		t.Run(row.Spec, func(t *testing.T) {
			t.Parallel()
			e := SimCEngine{binary: binary, auctionBinary: binary, iterations: 100, timeout: 60 * time.Second, limit: make(chan struct{}, 1)}
			in := row.input(t)
			if err := ValidateInput(in); err != nil {
				t.Fatal(err)
			}
			targets := []int{1}
			limited := healerDamageModels[in.Spec].limited()
			if limited {
				targets = append(targets, 5)
			}
			for _, n := range targets {
				in.Precision = auctionCandidatePrecision
				if n == 5 {
					in.Targets = n
					in.Scenario = "aoe"
				}
				ctx := context.Background()
				var candidates []batchCandidate
				for _, gem := range []int{240900, 240904, 240908, 240890, 240892} {
					candidates = append(candidates, batchCandidate{GearChanges: []GearChange{{Slot: "finger1", ItemID: 159459, BonusIDs: []int{12854, 13750}, GemIDs: []int{gem}, EnchantID: 7967}}})
				}
				base, err := e.Simulate(ctx, in)
				if err != nil || base.DPSMean <= 0 || (limited && !base.ModelWarning) {
					t.Fatalf("baseline: %v", err)
				}
				single := in
				single.GearChanges = candidates[0].GearChanges
				solo, err := e.Simulate(ctx, single)
				if err != nil {
					t.Fatal(err)
				}
				for _, iters := range []int{100, 750} {
					if iters == 750 {
						in.Precision = auctionFinalistPrecision
					}
					scores, err := e.SimulateBatch(ctx, simulationBatch{Base: in, Candidates: candidates, MixedSlots: iters == 100})
					if err != nil || len(scores) != 5 {
						t.Fatalf("batch %d: %v", iters, err)
					}
					best := 0.
					for index, r := range scores {
						if limited && iters == 750 {
							individual := in
							individual.GearChanges = candidates[index].GearChanges
							check, err := e.Simulate(ctx, individual)
							if err != nil || check.DPSMean != r.DPSMean || check.DPSError != r.DPSError || !check.ModelWarning {
								t.Fatalf("finalist %d differs from solo or lost warning: %v", index, err)
							}
						}
						if r.DPSMean <= 0 || r.Iterations != iters || (limited && !r.ModelWarning) {
							t.Fatalf("bad score %f %d", r.DPSMean, r.Iterations)
						}
						if r.DPSMean > best {
							best = r.DPSMean
						}
					}
					t.Logf("targets=%d %s baseline=%.3f iterations=%d max=%.3f", n, row.Spec, base.DPSMean, iters, best)
					if iters == 100 && (scores[0].DPSMean != solo.DPSMean || scores[0].DPSError != solo.DPSError) {
						t.Fatal("mismatched candidate")
					}
				}
			}
		})
	}
}

func (row auctionArmoryControl) input(t *testing.T) SimulationInput {
	t.Helper()
	in := nativeGearInput(t)
	in.Spec = row.Spec
	in.Precision = auctionCandidatePrecision
	in.TalentLoadout = row.Talents
	in.Armory.Profile = json.RawMessage(fmt.Sprintf(`{"name":"DpsControl","level":90,"character_class":{"id":%d},"race":{"id":%d},"realm":{"name":"Control"},"active_spec":{"id":%d},"specializations":{"href":"local"},"equipment":{"href":"local"}}`, row.ClassID, row.Race, row.ID))
	in.Armory.Specializations = json.RawMessage(fmt.Sprintf(`{"active_specialization":{"id":%d},"specializations":[{"specialization":{"id":%d},"loadouts":[{"is_active":true,"selected_class_talents":[],"selected_spec_talents":[],"talent_loadout_code":"%s"}]}]}`, row.ID, row.ID, row.Talents))
	in.Armory.Equipment = json.RawMessage(fmt.Sprintf(`{"equipped_items":%s}`, row.Equipment))
	return in
}
