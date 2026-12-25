package rotationlab

import (
	"context"
	"encoding/json"
	"os"
	"slices"
	"testing"
	"time"
)

// SimC 18428cd maps bonus 13767 to item effect 234413, driver 1296870.
// Its low-health RPPM multiplier is provisional. Vary only the embellishment
// in the synthetic control, never strip it from a player's measurement.
func TestAdornedFangMarketWarning(t *testing.T) {
	binary := os.Getenv("GILDRA_ROTATION_SIMC")
	if binary == "" {
		t.Skip("requires native SimC")
	}
	e := SimCEngine{binary: binary, auctionBinary: binary, iterations: 100, timeout: time.Minute, limit: make(chan struct{}, 1)}
	for _, row := range auctionArmoryControls(t) {
		if row.Spec != "assassination-rogue" {
			continue
		}
		var items []map[string]json.RawMessage
		if err := json.Unmarshal(row.Equipment, &items); err != nil {
			t.Fatal(err)
		}
		found := 0
		for _, item := range items {
			var bonuses []int
			if item["bonus_list"] == nil {
				continue
			}
			if err := json.Unmarshal(item["bonus_list"], &bonuses); err != nil {
				t.Fatal(err)
			}
			if i := slices.Index(bonuses, 13767); i >= 0 {
				var host struct{ ID int }
				if err := json.Unmarshal(item["item"], &host); err != nil || host.ID != 244569 {
					t.Fatal("unexpected embellishment host")
				}
				found++
				data, err := json.Marshal(slices.Delete(bonuses, i, i+1))
				if err != nil {
					t.Fatal(err)
				}
				item["bonus_list"] = data
			}
		}
		if found != 1 {
			t.Fatal("missing Adorned Fang")
		}
		control := row
		data, err := json.Marshal(items)
		if err != nil {
			t.Fatal(err)
		}
		control.Equipment = data
		for _, pair := range []struct {
			row     auctionArmoryControl
			warning bool
		}{{row, true}, {control, false}} {
			in := pair.row.input(t)
			for _, changes := range [][]GearChange{nil, {{Slot: "trinket1", ItemID: 245855}}} {
				in.GearChanges = changes
				score, err := e.Simulate(context.Background(), in)
				if err != nil || score.DPSMean <= 0 || score.ModelWarning != pair.warning {
					t.Fatalf("expected warning %t, got %t, err %v", pair.warning, score.ModelWarning, err)
				}
			}
		}
		return
	}
	t.Fatal("missing Assassination control")
}
