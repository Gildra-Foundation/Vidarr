package rotationlab

import (
	"context"
	"os"
	"testing"
	"time"
)

func TestAuctionArmoryVariantMatrix(t *testing.T) {
	binary := os.Getenv("GILDRA_ROTATION_SIMC")
	if binary == "" {
		t.Skip("requires native SimC with item metadata")
	}
	e := SimCEngine{binary: binary, iterations: 100, timeout: 30 * time.Second, limit: make(chan struct{}, 4)}
	for spec, ref := range supportedSpecs {
		if ref.Role == "heal" && healerDamageModels[spec].actor == "" {
			continue
		}
		spec := spec
		t.Run(spec, func(t *testing.T) {
			t.Parallel()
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
