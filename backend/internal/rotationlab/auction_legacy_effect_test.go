package rotationlab

import (
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
)

// Use the same character import, talents, native APL and item serialization as
// the market worker. The offline paired runner only varies the binary.
func TestLegacyMarketActors(t *testing.T) {
	root, source := os.Getenv("GILDRA_LEGACY_PLANS"), os.Getenv("GILDRA_CATALOG_AUDIT")
	if root == "" || source == "" {
		t.Skip("requires paired market plans")
	}
	e := SimCEngine{iterations: 100}
	for _, actor := range auctionArmoryControls(t) {
		dir := filepath.Join(root, actor.Spec)
		if err := os.MkdirAll(dir, 0700); err != nil {
			t.Fatal(err)
		}
		in := actor.input(t)
		profile, err := e.profileForInput(in, dir)
		if err != nil {
			t.Fatal(err)
		}
		args := e.arguments(in, "report.json", profile)
		if len(args) == 0 {
			t.Fatal("missing actor")
		}
		args[0] = "armory.simc"
		plans := map[string]map[string][]string{}
		for _, region := range []string{"eu-20261225-0622", "us-20261225-0018"} {
			data, err := os.ReadFile(filepath.Join(source, region+"."+actor.Spec+".input.json"))
			if err != nil {
				t.Fatal(err)
			}
			var plan GearVariantRequest
			if json.Unmarshal(data, &plan) != nil || plan.Spec != actor.Spec || plan.CharacterLevel != 90 {
				t.Fatal("bad plan")
			}
			changes := map[string][]string{}
			for _, v := range plan.Variants {
				slots := []string{v.Change.Slot}
				if v.Change.Slot == "trinket1" || v.Change.Slot == "trinket2" {
					slots = []string{"trinket1", "trinket2"}
				}
				for _, slot := range slots {
					change := v.Change
					change.Slot = slot
					changes[v.Key] = append(changes[v.Key], serializeGearChange(change))
				}
			}
			plans[region] = changes
		}
		data, err := json.Marshal(map[string]any{"args": args, "plans": plans})
		if err != nil {
			t.Fatal(err)
		}
		if err = os.WriteFile(filepath.Join(dir, "plans.json"), data, 0600); err != nil {
			t.Fatal(err)
		}
	}
}
