package rotationlab

import (
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"strconv"
	"testing"
	"time"
)

// Rebuild the comparison from both realms, deduplicating only mechanically
// identical configurations. Keep errors alongside the unresolved variant.
func TestRegionNecklaces(t *testing.T) { measureRegion(t, false) }
func TestRegionDiamonds(t *testing.T)  { measureRegion(t, true) }

func measureRegion(t *testing.T, diamonds bool) {
	binary, dir := os.Getenv("GILDRA_ROTATION_SIMC"), os.Getenv("GILDRA_REGION_REPLAY")
	if binary == "" || dir == "" {
		t.Skip("requires prepared regional snapshot and native SimC")
	}
	fixture, actor := readEversongInput(t, dir, "region")
	engine := SimCEngine{binary: binary, auctionBinary: binary, iterations: 100, timeout: 180 * time.Second, limit: make(chan struct{}, 5)}
	type result struct {
		Key    string             `json:"key"`
		Gem    int                `json:"gem"`
		Scores []batchMeasurement `json:"scores"`
	}
	out := struct {
		SHA256   string                `json:"sha256"`
		Variants []GearVariantMetadata `json:"variants"`
		Results  []*result             `json:"results"`
	}{SHA256: fixture.SHA256}
	type task struct {
		input SimulationInput
		row   *result
	}
	var tasks []task
	add := func(key string, gem int, in SimulationInput) {
		row := &result{Key: key, Gem: gem}
		out.Results = append(out.Results, row)
		tasks = append(tasks, task{in, row})
	}
	output := "region.scores.json"
	if diamonds {
		output = "region.gems.json"
	} else {
		add("equipped", 0, actor)
		var gear struct {
			Items []json.RawMessage `json:"equipped_items"`
		}
		if err := json.Unmarshal(fixture.Equipment, &gear); err != nil {
			t.Fatal(err)
		}
		keep := gear.Items[:0]
		for _, item := range gear.Items {
			var v struct{ Slot struct{ Type string } }
			if err := json.Unmarshal(item, &v); err != nil {
				t.Fatal(err)
			}
			if v.Slot.Type != "NECK" {
				keep = append(keep, item)
			}
		}
		if len(keep) != len(gear.Items)-1 {
			t.Fatal("missing neck")
		}
		gear.Items = keep
		empty := actor
		snapshot := *actor.Armory
		empty.Armory = &snapshot
		raw, err := json.Marshal(gear)
		if err != nil {
			t.Fatal(err)
		}
		empty.Armory.Equipment = raw
		add("empty", 0, empty)
	}
	for start := 0; start < len(fixture.Variants); start += maxVariantBatchSize {
		part := fixture.Variants[start:min(start+maxVariantBatchSize, len(fixture.Variants))]
		req := GearVariantRequest{Spec: fixture.Spec, CharacterLevel: 90}
		for _, v := range part {
			req.Variants = append(req.Variants, v.GearVariantInput)
		}
		meta, err := engine.ResolveGearVariants(context.Background(), req)
		if err != nil || len(meta.Variants) != len(part) {
			t.Fatalf("metadata: %v", err)
		}
		for i, v := range meta.Variants {
			q := part[i]
			if v.Key != q.Key || v.ItemID != q.Change.ItemID {
				t.Fatal("wrong variant")
			}
			out.Variants = append(out.Variants, v)
			if v.Error != "" {
				t.Log(v.Key, v.Error)
				continue
			}
			if v.InventoryType != 2 || v.RequiredLevel > 90 || v.ItemLevel <= 0 {
				t.Fatal("invalid neck")
			}
			gems := []int{0}
			if diamonds {
				c := v.Enhancements.SocketColors
				if v.MetadataVersion != 3 || v.Enhancements.Status != "verified" || len(c) != 3 || c[0] != 14 || v.ItemLevel < 80 {
					continue
				}
				gems = []int{240971, 240983}
			}
			for _, gem := range gems {
				in := actor
				change := q.Change
				if gem > 0 {
					change.GemIDs = []int{gem}
				}
				in.GearChanges = []GearChange{change}
				add(v.Key, gem, in)
			}
		}
	}
	if len(tasks) == 0 {
		t.Fatal("no measurable configurations")
	}
	t.Logf("%d tasks", len(tasks))
	t.Run("scores", func(t *testing.T) {
		for _, job := range tasks {
			job := job
			t.Run(job.row.Key+"-"+strconv.Itoa(job.row.Gem), func(t *testing.T) {
				t.Parallel()
				for _, precision := range []string{auctionCandidatePrecision, auctionFinalistPrecision} {
					in := job.input
					in.Precision = precision
					score, err := engine.Simulate(context.Background(), in)
					if err != nil {
						t.Fatal(err)
					}
					job.row.Scores = append(job.row.Scores, eversongMeasurement(score))
				}
			})
		}
	})
	if t.Failed() {
		return
	}
	data, err := json.Marshal(out)
	if err != nil {
		t.Fatal(err)
	}
	if err = os.WriteFile(filepath.Join(dir, output), data, 0600); err != nil {
		t.Fatal(err)
	}
}

func TestRegionReferences(t *testing.T) {
	binary, dir := os.Getenv("GILDRA_ROTATION_SIMC"), os.Getenv("GILDRA_REGION_REPLAY")
	if binary == "" || dir == "" {
		t.Skip("requires prepared regional references and native SimC")
	}
	fixture, _ := readEversongInput(t, dir, "refs")
	engine := SimCEngine{binary: binary, auctionBinary: binary, iterations: 100, timeout: 180 * time.Second, limit: make(chan struct{}, 1)}
	req := GearVariantRequest{Spec: fixture.Spec, CharacterLevel: 90}
	for _, v := range fixture.Variants {
		req.Variants = append(req.Variants, v.GearVariantInput)
	}
	meta, err := engine.ResolveGearVariants(context.Background(), req)
	if err != nil || len(meta.Variants) != len(req.Variants) {
		t.Fatalf("metadata: %v", err)
	}
	data, err := json.Marshal(struct {
		SHA256   string                `json:"sha256"`
		Variants []GearVariantMetadata `json:"variants"`
	}{fixture.SHA256, meta.Variants})
	if err != nil {
		t.Fatal(err)
	}
	if err = os.WriteFile(filepath.Join(dir, "refs.scores.json"), data, 0600); err != nil {
		t.Fatal(err)
	}
}

func TestRegionOwned(t *testing.T) {
	binary, dir := os.Getenv("GILDRA_ROTATION_SIMC"), os.Getenv("GILDRA_REGION_REPLAY")
	if binary == "" || dir == "" {
		t.Skip("requires prepared regional profile and native SimC")
	}
	fixture, actor := readEversongInput(t, dir, "region")
	engine := SimCEngine{binary: binary, auctionBinary: binary, iterations: 100, timeout: 180 * time.Second, limit: make(chan struct{}, 1)}
	out := struct {
		SHA256 string                     `json:"sha256"`
		Scores map[int][]batchMeasurement `json:"scores"`
	}{fixture.SHA256, map[int][]batchMeasurement{}}
	for _, gem := range []int{240971, 240983} {
		in := ownedGemInput(t, actor, gem)
		for _, precision := range []string{auctionCandidatePrecision, auctionFinalistPrecision} {
			in.Precision = precision
			score, err := engine.Simulate(context.Background(), in)
			if err != nil {
				t.Fatal(err)
			}
			out.Scores[gem] = append(out.Scores[gem], eversongMeasurement(score))
		}
	}
	data, err := json.Marshal(out)
	if err != nil {
		t.Fatal(err)
	}
	if err = os.WriteFile(filepath.Join(dir, "region.owned.json"), data, 0600); err != nil {
		t.Fatal(err)
	}
}
