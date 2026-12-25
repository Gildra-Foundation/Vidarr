package rotationlab

import (
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"slices"
	"testing"
	"time"
)

// Compare the same snapshot variants before and after the two DBC additions.
// An absent tuning record must still fail closed.
func TestAuctionTuningBackport(t *testing.T) {
	dir, old, updated := os.Getenv("GILDRA_CATALOG_AUDIT"), os.Getenv("GILDRA_CONTROL_SIMC"), os.Getenv("GILDRA_ROTATION_SIMC")
	if dir == "" || old == "" || updated == "" {
		t.Skip("requires prepare-native and both SimC builds")
	}
	seen := map[int]map[string]bool{6772: {}, 7492: {}, 6919: {}}
	count := 0
	for _, row := range auctionArmoryControls(t) {
		req := GearVariantRequest{Spec: row.Spec, CharacterLevel: 90}
		ids := map[string]int{}
		for _, region := range []string{"eu-20261225-0622", "us-20261225-0018"} {
			raw, err := os.ReadFile(filepath.Join(dir, region+"."+row.Spec+".input.json"))
			if err != nil {
				t.Fatal(err)
			}
			var input GearVariantRequest
			if err = json.Unmarshal(raw, &input); err != nil || input.Spec != row.Spec {
				t.Fatal("invalid input", err)
			}
			for _, v := range input.Variants {
				for _, m := range v.Change.Modifiers {
					if m.Type == 28 && seen[m.Value] != nil && ids[v.Key] == 0 {
						ids[v.Key] = m.Value
						seen[m.Value][v.Key] = true
						req.Variants = append(req.Variants, v)
					}
				}
			}
		}
		if len(req.Variants) == 0 {
			continue
		}
		resolve := func(binary string) []GearVariantMetadata {
			e := SimCEngine{binary: binary, timeout: time.Minute, limit: make(chan struct{}, 1)}
			r, err := e.ResolveGearVariants(context.Background(), req)
			if err != nil || len(r.Variants) != len(req.Variants) {
				t.Fatal(row.Spec, err)
			}
			return r.Variants
		}
		before, after := resolve(old), resolve(updated)
		for i, v := range req.Variants {
			a, b := before[i], after[i]
			id := ids[v.Key]
			if a.Key != v.Key || b.Key != v.Key || a.Error != "item_variant_unverified" || a.ItemID != b.ItemID || a.ItemLevel != b.ItemLevel || a.RequiredLevel != b.RequiredLevel {
				t.Fatalf("%s %d: unexpected control %+v -> %+v", row.Spec, id, a, b)
			}
			if id == 6919 {
				if b.Error != a.Error || b.NativeContentTuningV1 != nil {
					t.Fatalf("unverified tuning accepted: %+v", b)
				}
				continue
			}
			level := 253
			if slices.Contains(v.Change.BonusIDs, 13901) {
				level = 260
			}
			if b.Error != "" || b.MetadataVersion != 3 || b.ItemLevel != level || b.RequiredLevel != 90 || b.NativeContentTuningV1 == nil || *b.NativeContentTuningV1 != [2]int{id, 90} {
				t.Fatalf("%s %d: %+v", row.Spec, id, b)
			}
			count++
		}
	}
	for id, keys := range seen {
		t.Log(id, len(keys))
	}
	if len(seen[6772]) != 7 || len(seen[7492]) != 1 || len(seen[6919]) != 6 || count != 91 {
		t.Fatal("incomplete tuning controls")
	}
	t.Log("recovered spec variants", count)
}
