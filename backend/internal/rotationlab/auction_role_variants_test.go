package rotationlab

import (
	"context"
	"encoding/json"
	"os"
	"strings"
	"testing"
	"time"
)

// Limit the number of callers even when go test -parallel exceeds the
// worker capacity. These tests cover item resolution, not overload rejection.
func variantProbeSlots(n int) func(*testing.T) {
	slots := make(chan struct{}, n)
	return func(t *testing.T) {
		t.Parallel()
		slots <- struct{}{}
		t.Cleanup(func() { <-slots })
	}
}

func TestAuctionArmoryVariantMatrix(t *testing.T) {
	binary := os.Getenv("GILDRA_ROTATION_SIMC")
	if binary == "" {
		t.Skip("requires native SimC with item metadata")
	}
	e := SimCEngine{binary: binary, iterations: 100, timeout: 30 * time.Second, limit: make(chan struct{}, 4)}
	admit := variantProbeSlots(cap(e.limit))
	for spec, ref := range supportedSpecs {
		if ref.Role == "heal" && healerDamageModels[spec].actor == "" {
			continue
		}
		spec := spec
		t.Run(spec, func(t *testing.T) {
			admit(t)
			req := GearVariantRequest{Spec: spec, CharacterLevel: 90, Variants: []GearVariantInput{
				{Key: "ring", Change: GearChange{Slot: "finger1", ItemID: 159459, BonusIDs: []int{12854, 13750}}},
				{Key: "ring2", Change: GearChange{Slot: "finger2", ItemID: 249920}},
			}}
			for _, n := range []int{1, 2} {
				req.Variants = req.Variants[:n]
				r, err := e.ResolveGearVariants(context.Background(), req)
				if err != nil || len(r.Variants) != n {
					t.Fatalf("%d: %v", n, err)
				}
				for i, v := range r.Variants {
					if v.Error != "" || v.ItemID != req.Variants[i].Change.ItemID || v.Key != req.Variants[i].Key || v.ItemLevel <= 0 || v.InventoryType != 11 || len(v.Stats) == 0 {
						t.Fatalf("%d: invalid ring %d %v %d %d", n, i, v.Error, v.ItemLevel, v.InventoryType)
					}
				}
			}
		})
	}
}

func TestAuctionDonorVariants(t *testing.T) {
	binary := os.Getenv("GILDRA_ROTATION_SIMC")
	if binary == "" {
		t.Skip("requires native SimC with item metadata")
	}
	e := SimCEngine{binary: binary, iterations: 100, timeout: 60 * time.Second, limit: make(chan struct{}, 3)}
	admit := variantProbeSlots(cap(e.limit))
	for _, row := range auctionArmoryControls(t) {
		row := row
		t.Run(row.Spec, func(t *testing.T) {
			admit(t)
			var items []struct {
				Slot  struct{ Type string }
				Item  struct{ ID int }
				Bonus []int `json:"bonus_list"`
			}
			if err := json.Unmarshal(row.Equipment, &items); err != nil || len(items) < 15 {
				t.Fatalf("invalid items: %v", err)
			}
			req := GearVariantRequest{Spec: row.Spec, CharacterLevel: 90}
			for _, item := range items {
				slot := strings.ToLower(item.Slot.Type)
				if strings.HasPrefix(slot, "finger_") || strings.HasPrefix(slot, "trinket_") {
					slot = strings.ReplaceAll(slot, "_", "")
				}
				req.Variants = append(req.Variants, GearVariantInput{Key: slot, Change: GearChange{Slot: slot, ItemID: item.Item.ID, BonusIDs: item.Bonus}})
			}
			r, err := e.ResolveGearVariants(context.Background(), req)
			if err != nil || len(r.Variants) != len(items) {
				t.Fatalf("resolve: %v", err)
			}
			for i, v := range r.Variants {
				if v.Error != "" || v.ItemID != items[i].Item.ID || v.Key != req.Variants[i].Key || v.ItemLevel <= 0 || v.InventoryType <= 0 || v.ItemClassID == 2 && !validGearVariantWeapon(v.Weapon) {
					t.Errorf("invalid %s %d %s %d %d", v.Key, v.ItemID, v.Error, v.ItemLevel, v.InventoryType)
				}
			}
			t.Logf("%s items=%d", row.Spec, len(items))
		})
	}
}

func TestNativeBonusMultiplicity(t *testing.T) {
	changes := []GearChange{
		{Slot: "finger1", ItemID: 159459, BonusIDs: []int{12854, 13440}},
		{Slot: "finger1", ItemID: 159459, BonusIDs: []int{12854, 12854, 13440}},
	}
	in := nativeGearInput(t)
	in.Precision = auctionCandidatePrecision
	req := GearVariantRequest{Spec: in.Spec, CharacterLevel: 90, Variants: []GearVariantInput{{Key: "single", Change: changes[0]}, {Key: "repeat", Change: changes[1]}}}
	if err := validateVariantRequest(req); err != nil {
		t.Fatal(err)
	}
	keys := gearVariantKeys(req)
	if keys[0] == keys[1] || !strings.Contains(serializeGearChange(changes[1]), "bonus_id=12854/12854/13440") {
		t.Fatal("lost native bonus multiplicity")
	}
	batch := simulationBatch{Base: in, Candidates: []batchCandidate{{GearChanges: changes[:1]}, {GearChanges: changes[1:]}}}
	if err := batch.validate(); err != nil {
		t.Fatal(err)
	}
	in.GearChanges = changes[1:]
	if err := ValidateInput(in); err != nil {
		t.Fatal(err)
	}
	in.Armory = nil
	if ValidateInput(in) == nil {
		t.Fatal("replacement without armory")
	}
	for _, bad := range [][]int{{12854, 0}, {12854, 1000001}, make([]int, 21)} {
		if len(bad) == 21 {
			for i := range bad {
				bad[i] = 12854
			}
		}
		req.Variants[1].Change.BonusIDs = bad
		changes[1].BonusIDs = bad
		if validateVariantRequest(req) == nil || batch.validate() == nil {
			t.Fatal("invalid bonuses")
		}
	}
}

func TestFrostDeathKnightWeaponProbes(t *testing.T) {
	binary := os.Getenv("GILDRA_ROTATION_SIMC")
	if binary == "" {
		t.Skip("requires patched SimC")
	}
	engine := SimCEngine{binary: binary, timeout: time.Minute, limit: make(chan struct{}, 1)}
	req := GearVariantRequest{Spec: "frost-death-knight", CharacterLevel: 90, Variants: []GearVariantInput{
		{Key: "hammer", Change: GearChange{Slot: "main_hand", ItemID: 2525, ContextID: 14, Modifiers: []ItemModifier{{Type: 28, Value: 378}}}},
		{Key: "sword", Change: GearChange{Slot: "main_hand", ItemID: 25}},
		{Key: "second", Change: GearChange{Slot: "off_hand", ItemID: 25}},
	}}
	result, err := engine.ResolveGearVariants(context.Background(), req)
	if err != nil || len(result.Variants) != 3 {
		t.Fatal(err)
	}
	for i, v := range result.Variants {
		if v.Error != "" || v.Key != req.Variants[i].Key || v.ItemID != req.Variants[i].Change.ItemID || v.ItemLevel <= 0 || v.Weapon == nil {
			t.Fatalf("probe %d: %+v", i, v)
		}
	}
}

// Stormwatcher allocates intellect twice (2 + 8 at item level 13).
// The JSON report used to keep only the second allocation.
func TestAuctionRepeatedItemStat(t *testing.T) {
	binary := os.Getenv("GILDRA_ROTATION_SIMC")
	if binary == "" {
		t.Skip("requires patched SimC")
	}
	engine := SimCEngine{binary: binary, timeout: time.Minute, limit: make(chan struct{}, 1)}
	req := GearVariantRequest{Spec: "frost-mage", CharacterLevel: 90, Variants: []GearVariantInput{
		{Key: "stormwatcher", Change: GearChange{Slot: "main_hand", ItemID: 207559}},
		{Key: "wand", Change: GearChange{Slot: "main_hand", ItemID: 164351}},
	}}
	result, err := engine.ResolveGearVariants(context.Background(), req)
	if err != nil || len(result.Variants) != 2 {
		t.Fatal(err)
	}
	for i, v := range result.Variants {
		if v.Error != "" || v.Key != req.Variants[i].Key || v.ItemID != req.Variants[i].Change.ItemID || v.Stats["intellect"] != []float64{10, 17}[i] || v.Stats["stamina"] != []float64{3, 4}[i] {
			t.Fatalf("probe %d: %+v", i, v)
		}
	}
}
