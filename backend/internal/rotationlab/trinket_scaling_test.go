package rotationlab

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"testing"
	"time"
)

// Use the same actor for the already equipped item and the Gear Picker
// replacement. The auction path must not depend on a synthetic bonus list.
func TestModernTrinketArmoryParity(t *testing.T) {
	binary, dir := os.Getenv("GILDRA_ROTATION_SIMC"), os.Getenv("GILDRA_REGION_REPLAY")
	if binary == "" || dir == "" {
		t.Skip("requires prepared trinket replay and patched SimC")
	}
	fixture, original := readEversongInput(t, dir, "trinket")
	e := SimCEngine{binary: binary, auctionBinary: binary, iterations: 100, timeout: time.Minute, limit: make(chan struct{}, 1)}
	measure := func(in SimulationInput) SimulationResult {
		t.Helper()
		score, err := e.Simulate(context.Background(), in)
		if err != nil {
			t.Fatal(err)
		}
		if score.DPSMean <= 0 || score.Iterations != 100 {
			t.Fatalf("invalid measurement %v/%v", score.DPSMean, score.Iterations)
		}
		return score
	}
	for i := 1; i <= 2; i++ {
		slot := fmt.Sprintf("trinket%d", i)
		var gear struct {
			Items []json.RawMessage `json:"equipped_items"`
		}
		if err := json.Unmarshal(fixture.Equipment, &gear); err != nil {
			t.Fatal(err)
		}
		replaced := 0
		for index, raw := range gear.Items {
			var item struct{ Slot struct{ Type string } }
			if err := json.Unmarshal(raw, &item); err != nil {
				t.Fatal(err)
			}
			if item.Slot.Type == fmt.Sprintf("TRINKET_%d", i) {
				gear.Items[index] = json.RawMessage(fmt.Sprintf(`{"slot":{"type":"TRINKET_%d"},"item":{"id":245855},"quantity":1}`, i))
				replaced++
			}
		}
		if replaced != 1 {
			t.Fatal("missing trinket slot")
		}
		data, err := json.Marshal(gear)
		if err != nil {
			t.Fatal(err)
		}
		owned := original
		armory := *original.Armory
		armory.Equipment = data
		owned.Armory = &armory
		candidate := original
		candidate.GearChanges = []GearChange{{Slot: slot, ItemID: 245855}}
		worn, plain := measure(owned), measure(candidate)
		candidate.GearChanges[0].BonusIDs = []int{13669}
		scaled := measure(candidate)
		for _, result := range []SimulationResult{worn, plain} {
			if result.DPSMean != scaled.DPSMean || result.DPSError != scaled.DPSError {
				t.Fatalf("%s equipped %v plain %v scaled %v", slot, worn.DPSMean, plain.DPSMean, scaled.DPSMean)
			}
		}
	}
}
