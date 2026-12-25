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
func TestRegionNecklaces(t *testing.T) { measureRegion(t, "region", false) }
func TestRegionDiamonds(t *testing.T)  { measureRegion(t, "region", true) }

func TestAllNecklaces(t *testing.T) { measureRegion(t, "neck", false) }

func measureRegion(t *testing.T, name string, diamonds bool) {
	binary, dir := os.Getenv("GILDRA_ROTATION_SIMC"), os.Getenv("GILDRA_REGION_REPLAY")
	if binary == "" || dir == "" {
		t.Skip("requires prepared regional snapshot and native SimC")
	}
	fixture, actor := readEversongInput(t, dir, name)
	engine := SimCEngine{binary: binary, auctionBinary: binary, iterations: 100, timeout: 180 * time.Second, limit: make(chan struct{}, 5)}
	type result struct {
		Key    string             `json:"key"`
		Gem    int                `json:"gem"`
		Scores []batchMeasurement `json:"scores"`
		Error  string             `json:"error,omitempty"`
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
	if name == "neck" {
		output = "neck.combat.json"
	} else if diamonds {
		output = "region.gems.json"
	} else {
		add("equipped", 0, actor)
		empty := emptyNeckInput(t, fixture, actor)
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
			c := v.Enhancements.SocketColors
			supportsGem := v.MetadataVersion == 3 && v.Enhancements.Status == "verified" && len(c) == 3 && c[0] == 14 && v.ItemLevel >= 80
			if name == "neck" {
				// These variants are bound to the same actor and already measured by TestRegionNecklaces and TestRegionDiamonds.
				if v.ItemID == 240948 || v.ItemID == 258911 {
					continue
				}
				if supportsGem {
					gems = append(gems, 240971, 240983)
				}
			} else if diamonds {
				if !supportsGem {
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
						if name == "neck" {
							job.row.Error = "simulation_failed"
							t.Log(err)
							return
						}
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

func TestRegionReferences(t *testing.T) { resolveRegion(t, "refs") }
func TestFrostRingMetadata(t *testing.T) {
	resolveRegion(t, "frost-ring")
	resolveRegion(t, "frost-ringrefs")
}

func TestTrinketMetadata(t *testing.T) {
	for _, prefix := range []string{"trinket", "frost-trinket"} {
		resolveRegion(t, prefix)
		resolveRegion(t, prefix+"refs")
	}
}

func TestRingMetadata(t *testing.T) {
	resolveRegion(t, "ring")
	resolveRegion(t, "ringrefs")
}

func TestNecklaceMetadata(t *testing.T) {
	resolveRegion(t, "neck")
	resolveRegion(t, "neckrefs")
}
func resolveRegion(t *testing.T, name string) {
	binary, dir := os.Getenv("GILDRA_ROTATION_SIMC"), os.Getenv("GILDRA_REGION_REPLAY")
	if binary == "" || dir == "" {
		t.Skip("requires prepared regional references and native SimC")
	}
	var fixture eversongInput
	raw, err := os.ReadFile(filepath.Join(dir, name+".input.json"))
	if err != nil {
		t.Fatal(err)
	}
	spec := "fury-warrior"
	if name == "frost-ring" || name == "frost-ringrefs" || name == "frost-trinket" || name == "frost-trinketrefs" {
		spec = "frost-death-knight"
	}
	if json.Unmarshal(raw, &fixture) != nil || fixture.Spec != spec || len(fixture.Variants) == 0 || fixture.SHA256 == "" {
		t.Fatal("invalid regional metadata request")
	}
	engine := SimCEngine{binary: binary, auctionBinary: binary, iterations: 100, timeout: 180 * time.Second, limit: make(chan struct{}, 1)}
	var variants []GearVariantMetadata
	for start := 0; start < len(fixture.Variants); start += maxVariantBatchSize {
		req := GearVariantRequest{Spec: fixture.Spec, CharacterLevel: 90}
		for _, v := range fixture.Variants[start:min(start+maxVariantBatchSize, len(fixture.Variants))] {
			req.Variants = append(req.Variants, v.GearVariantInput)
		}
		meta, err := engine.ResolveGearVariants(context.Background(), req)
		if err != nil || len(meta.Variants) != len(req.Variants) {
			t.Fatalf("metadata: %v", err)
		}
		for i, v := range meta.Variants {
			q := req.Variants[i]
			if v.Key != q.Key || v.ItemID != q.Change.ItemID {
				t.Fatal("wrong variant")
			}
			variants = append(variants, v)
		}
	}
	data, err := json.Marshal(struct {
		SHA256   string                `json:"sha256"`
		Variants []GearVariantMetadata `json:"variants"`
	}{fixture.SHA256, variants})
	if err != nil {
		t.Fatal(err)
	}
	if err = os.WriteFile(filepath.Join(dir, name+".scores.json"), data, 0600); err != nil {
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

func emptyNeckInput(t *testing.T, fixture eversongInput, actor SimulationInput) SimulationInput {
	t.Helper()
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

	return empty
}

func TestRegionConfirmation(t *testing.T) { confirmRegionalScores(t, "region", false) }
func TestNeckConfirmation(t *testing.T)   { confirmRegionalScores(t, "neck", false) }

func TestNeckIndependent(t *testing.T) { confirmRegionalScores(t, "neck", true) }
func confirmRegionalScores(t *testing.T, name string, independent bool) {
	output := name
	if independent {
		output += ".independent"
	}
	regionScores(t, name, "finalists", output+".confirm", auctionConfirmPrecision, independent)
}

// Separate processes allow the cold replay to reveal only the current stage's
// requested scores. No finalist or oracle results are passed into screening.
func TestRegionColdStage(t *testing.T) {
	stage := os.Getenv("GILDRA_COLD_STAGE")
	if stage == "" {
		t.Skip("requires a cold replay stage")
	}
	precision, ok := map[string]string{
		"probe": auctionCandidatePrecision, "retry": auctionCandidatePrecision, "screen": auctionCandidatePrecision,
		"short": auctionFinalistPrecision, "oracle": auctionFinalistPrecision, "additional": auctionFinalistPrecision, "guard": auctionFinalistPrecision,
		"confirm": auctionConfirmPrecision, "oracleconfirm": auctionConfirmPrecision, "guardconfirm": auctionConfirmPrecision,
	}[stage]
	if !ok {
		t.Fatal("invalid replay stage")
	}
	regionScores(t, "cold", stage+".keys", stage+".scores", precision, false)
}

func regionScores(t *testing.T, name, request, output, precision string, independent bool) {
	binary, dir := os.Getenv("GILDRA_ROTATION_SIMC"), os.Getenv("GILDRA_REGION_REPLAY")
	if binary == "" || dir == "" {
		t.Skip("requires prepared regional finalists and native SimC")
	}
	fixture, actor := readEversongInput(t, dir, name)
	engine := SimCEngine{binary: binary, auctionBinary: binary, iterations: 100, timeout: 180 * time.Second, limit: make(chan struct{}, 5)}
	raw, err := os.ReadFile(filepath.Join(dir, request+".json"))
	if err != nil {
		t.Fatal(err)
	}
	var keys []string
	if json.Unmarshal(raw, &keys) != nil || len(keys) == 0 {
		t.Fatal("missing finalist list")
	}
	configs := map[string]SimulationInput{"empty/0": emptyNeckInput(t, fixture, actor), "equipped/0": actor}
	for _, gem := range []int{240971, 240983} {
		configs["equipped/"+strconv.Itoa(gem)] = ownedGemInput(t, actor, gem)
	}
	for _, v := range fixture.Variants {
		for _, gem := range []int{0, 240971, 240983} {
			change := v.Change
			if gem > 0 {
				change.GemIDs = []int{gem}
			}
			in := actor
			in.GearChanges = []GearChange{change}
			configs[v.Key+"/"+strconv.Itoa(gem)] = in
		}
	}
	scores := make([]batchMeasurement, len(keys))
	t.Run("confirm", func(t *testing.T) {
		for i, key := range keys {
			i, key := i, key
			t.Run(key, func(t *testing.T) {
				t.Parallel()
				input, ok := configs[key]
				if !ok {
					t.Fatal("unknown configuration")
				}
				input.Precision = precision
				if independent {
					scores[i] = independentAuctionMeasurement(t, binary, input, 1729012800+i, 10000)
					return
				}
				score, err := engine.Simulate(context.Background(), input)
				if err != nil {
					t.Fatal(err)
				}
				scores[i] = eversongMeasurement(score)
			})
		}
	})
	if t.Failed() {
		return
	}
	out := struct {
		SHA256 string                      `json:"sha256"`
		Scores map[string]batchMeasurement `json:"scores"`
	}{fixture.SHA256, map[string]batchMeasurement{}}
	for i, key := range keys {
		out.Scores[key] = scores[i]
	}
	data, err := json.Marshal(out)
	if err != nil {
		t.Fatal(err)
	}
	if err = os.WriteFile(filepath.Join(dir, output+".json"), data, 0600); err != nil {
		t.Fatal(err)
	}
}
