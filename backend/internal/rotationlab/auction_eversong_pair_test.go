package rotationlab

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"testing"
	"time"
)

type pairSelection struct {
	key     string
	changes []GearChange
	owned   []ownedEdit
}

func pairInputs(t *testing.T, dir string) (SimulationInput, []pairSelection, []string) {
	neck, in := readEversongInput(t, dir, "neck100-v3")
	shoulder, _ := readEversongInput(t, dir, "shoulder500")
	if neck.Talents != shoulder.Talents || !bytes.Equal(neck.Equipment, shoulder.Equipment) || !bytes.Equal(neck.Specializations, shoulder.Specializations) {
		t.Fatal("different actors")
	}
	var gear struct {
		Items []json.RawMessage `json:"equipped_items"`
	}
	if err := json.Unmarshal(neck.Equipment, &gear); err != nil {
		t.Fatal(err)
	}
	keep := gear.Items[:0]
	removed := map[string]bool{}
	for _, item := range gear.Items {
		var v struct{ Slot struct{ Type string } }
		if err := json.Unmarshal(item, &v); err != nil {
			t.Fatal(err)
		}
		switch v.Slot.Type {
		case "NECK", "SHOULDER":
			removed[v.Slot.Type] = true
		default:
			keep = append(keep, item)
		}
	}
	if len(removed) != 2 || len(keep)+2 != len(gear.Items) {
		t.Fatal("missing or duplicate slot")
	}
	gear.Items = keep
	raw, err := json.Marshal(gear)
	if err != nil {
		t.Fatal(err)
	}
	in.Armory.Equipment = raw
	sets := []pairSelection{{}}
	for _, axis := range [][]archivedVariant{neck.Variants, shoulder.Variants} {
		previous := sets
		for _, v := range axis {
			if v.Level == 0 {
				continue
			}
			for _, s := range previous {
				sets = append(sets, pairSelection{key: strings.TrimPrefix(s.key+"+"+v.Key, "+"), changes: append(append([]GearChange{}, s.changes...), v.Change)})
			}
		}
	}
	if len(sets) != 96 {
		t.Fatal(len(sets))
	}
	return in, sets, []string{neck.SHA256, shoulder.SHA256}
}

func measurePairs(t *testing.T, binary string, input SimulationInput, sets []pairSelection, batchSize int) map[string]batchMeasurement {
	// Profilesets require identical slot masks within each native call.
	shape := func(s pairSelection) string {
		var slots []string
		for _, change := range s.changes {
			slots = append(slots, change.Slot)
		}
		for _, edit := range s.owned {
			slots = append(slots, "owned:"+edit.SlotType)
		}
		return strings.Join(slots, "+")
	}
	sort.SliceStable(sets, func(i, j int) bool { return shape(sets[i]) < shape(sets[j]) })
	scores := make([]batchMeasurement, len(sets))
	t.Run("measure", func(t *testing.T) {
		for cursor := 0; cursor < len(sets); {
			lo := cursor
			cursor++
			for cursor < len(sets) && cursor-lo < batchSize && shape(sets[cursor]) == shape(sets[lo]) {
				cursor++
			}
			hi := cursor
			t.Run(fmt.Sprint(lo), func(t *testing.T) {
				t.Parallel()
				engine := SimCEngine{binary: binary, auctionBinary: binary, iterations: 100, timeout: 180 * time.Second, limit: make(chan struct{}, 1)}
				batch := simulationBatch{Base: input}
				if len(sets[lo].changes) == 0 && len(sets[lo].owned) == 0 {
					score, err := engine.Simulate(context.Background(), input)
					if err != nil {
						t.Fatal(err)
					}
					scores[0] = eversongMeasurement(score)
					return
				}
				for _, set := range sets[lo:hi] {
					batch.Candidates = append(batch.Candidates, batchCandidate{GearChanges: set.changes, OwnedChanges: set.owned})
				}
				result, err := engine.SimulateBatch(context.Background(), batch)
				if err != nil || len(result) != len(batch.Candidates) {
					t.Fatalf("batch: %v", err)
				}
				copy(scores[lo:], result)
			})
		}
	})
	if t.Failed() {
		t.FailNow()
	}
	result := map[string]batchMeasurement{}
	for i, set := range sets {
		result[set.key] = scores[i]
	}
	return result
}

// Simulate each distinct combination once, including either slot left empty.
// The web replay separately expands the physical lots at each shared budget.
func TestEversongPair(t *testing.T) {
	binary, dir := os.Getenv("GILDRA_ROTATION_SIMC"), os.Getenv("GILDRA_EVERSONG_REPLAY")
	if binary == "" || dir == "" {
		t.Skip("requires native SimC and prepared Eversong slices")
	}
	in, sets, sources := pairInputs(t, dir)
	for _, precision := range []string{auctionCandidatePrecision, auctionFinalistPrecision} {
		precision := precision
		t.Run(precision, func(t *testing.T) {
			input := in
			input.Precision = precision
			scores := measurePairs(t, binary, input, sets, 10)
			out := struct {
				Sources []string                    `json:"sources"`
				Scores  map[string]batchMeasurement `json:"scores"`
			}{sources, scores}
			data, err := json.Marshal(out)
			if err != nil {
				t.Fatal(err)
			}
			if err = os.WriteFile(filepath.Join(dir, "pair."+precision+".json"), data, 0600); err != nil {
				t.Fatal(err)
			}
		})
	}
}

// Cross-check the top five double replacements with both original pieces
// present. Single replacements cannot share the empty-slot baseline.
func TestEversongEquippedLeaders(t *testing.T) {
	binary, dir := os.Getenv("GILDRA_ROTATION_SIMC"), os.Getenv("GILDRA_EVERSONG_REPLAY")
	if binary == "" || dir == "" {
		t.Skip("requires native SimC and prepared Eversong slices")
	}
	neck, in := readEversongInput(t, dir, "neck100-v3")
	shoulder, _ := readEversongInput(t, dir, "shoulder500")
	changes := map[string]GearChange{}
	for _, axis := range []eversongInput{neck, shoulder} {
		for _, v := range axis.Variants {
			if v.Level != 0 {
				changes[v.Key] = v.Change
			}
		}
	}
	load := func(precision string) map[string]batchMeasurement {
		data, err := os.ReadFile(filepath.Join(dir, "pair."+precision+".json"))
		if err != nil {
			t.Fatal(err)
		}
		var result struct {
			Sources []string
			Scores  map[string]batchMeasurement
		}
		if err = json.Unmarshal(data, &result); err != nil || len(result.Sources) != 2 || result.Sources[0] != neck.SHA256 || result.Sources[1] != shoulder.SHA256 || len(result.Scores) != 96 {
			t.Fatal("missing or stale scores")
		}
		return result.Scores
	}
	screen := load(auctionCandidatePrecision)
	full := load(auctionFinalistPrecision)
	var keys []string
	for key := range screen {
		if strings.Contains(key, "+") {
			keys = append(keys, key)
		}
	}
	if len(keys) != 75 {
		t.Fatal("missing double replacement")
	}
	sort.Slice(keys, func(i, j int) bool { return screen[keys[i]].DPSMean > screen[keys[j]].DPSMean })
	for _, key := range keys[:5] {
		key := key
		t.Run(key, func(t *testing.T) {
			t.Parallel()
			actor := in
			actor.Precision = auctionFinalistPrecision
			actor.SkipBaseline = true
			for _, part := range strings.Split(key, "+") {
				actor.GearChanges = append(actor.GearChanges, changes[part])
			}
			e := SimCEngine{binary: binary, auctionBinary: binary, iterations: 100, timeout: 180 * time.Second, limit: make(chan struct{}, 1)}
			result, err := e.Simulate(context.Background(), actor)
			if err != nil {
				t.Fatal(err)
			}
			if result.DPSMean != full[key].DPSMean || result.DPSError != full[key].DPSError {
				t.Fatalf("equipped %.5f, empty %.5f", result.DPSMean, full[key].DPSMean)
			}
		})
	}
}

// Full-budget timing control only. Load the exhaustive reference after
// independent candidate generation and high-precision confirmation.
func TestEversongHybridPair(t *testing.T) {
	binary, dir := os.Getenv("GILDRA_ROTATION_SIMC"), os.Getenv("GILDRA_EVERSONG_REPLAY")
	if binary == "" || dir == "" {
		t.Skip("requires native SimC and prepared Eversong slices")
	}
	input, sets, sources := pairInputs(t, dir)
	var singles, offers []pairSelection
	for _, s := range sets {
		if len(s.changes) <= 1 {
			singles = append(singles, s)
		}
		if s.key != "" {
			offers = append(offers, s)
		}
	}
	input.Precision = auctionCandidatePrecision
	screen := measurePairs(t, binary, input, singles, 10)
	estimate := func(s pairSelection) float64 {
		keys := strings.Split(s.key, "+")
		value := screen[keys[0]].DPSMean
		if len(keys) == 2 {
			value *= screen[keys[1]].DPSMean / screen[""].DPSMean
		}
		return value
	}
	sort.SliceStable(offers, func(i, j int) bool { return estimate(offers[i]) > estimate(offers[j]) })
	input.Precision = auctionFinalistPrecision
	// Smaller batches let three workers share the five finalists.
	batchSize := 10
	if os.Getenv("GILDRA_EVERSONG_SPLIT") == "1" {
		batchSize = 2
	}
	checked := measurePairs(t, binary, input, append([]pairSelection{{}}, offers[:5]...), batchSize)
	raw, err := os.ReadFile(filepath.Join(dir, "pair.auction-finalist.json"))
	if err != nil {
		t.Fatal(err)
	}
	var full struct {
		Sources []string
		Scores  map[string]batchMeasurement
	}
	if err = json.Unmarshal(raw, &full); err != nil || len(full.Sources) != 2 || full.Sources[0] != sources[0] || full.Sources[1] != sources[1] || len(full.Scores) != len(sets) {
		t.Fatal("missing or stale reference")
	}
	var best, actual float64
	for _, score := range full.Scores {
		best = max(best, score.DPSMean)
	}
	for k, score := range checked {
		if score.DPSMean != full.Scores[k].DPSMean {
			t.Fatal("score mismatch", k)
		}
		actual = max(actual, score.DPSMean)
	}
	t.Logf("screen=%d verified=%d best=%.3f exhaustive=%.3f", len(screen), len(checked), actual, best)
	if actual != best {
		t.Fatal("missed winner")
	}
}
