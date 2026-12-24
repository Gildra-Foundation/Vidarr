package rotationlab

import (
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"testing"
)

// Recompute the full cross product, even where equivalent gems or prices
// could allow pruning. Keep per-neck files so each shard can be rerun alone.
func TestEversongSocketPairs(t *testing.T) {
	binary, dir := os.Getenv("GILDRA_ROTATION_SIMC"), os.Getenv("GILDRA_EVERSONG_REPLAY")
	if binary == "" || dir == "" {
		t.Skip("requires native SimC and prepared Eversong slices")
	}
	input, sets, sources := pairInputs(t, dir)
	_, equipped := readEversongInput(t, dir, "neck100-v3")
	gems, sources := socketPairGems(t, sources)
	hosts := 0
	for _, neck := range sets {
		if len(neck.changes) != 1 || neck.changes[0].Slot != "neck" {
			continue
		}
		if id := neck.changes[0].ItemID; id != 240948 && id != 258911 {
			continue
		}
		hosts++
		neck := neck
		t.Run(neck.key, func(t *testing.T) {
			for _, mode := range []string{"equipped", "empty"} {
				mode := mode
				t.Run(mode, func(t *testing.T) {
					actor := input
					if mode == "equipped" {
						actor = equipped
					}
					actor.Precision = auctionFinalistPrecision
					var jobs []pairSelection
					for _, set := range sets {
						if len(set.changes) == 0 || len(set.changes) > 1 && mode == "equipped" {
							continue
						}
						if set.key != neck.key && (len(set.changes) != 2 || !strings.HasPrefix(set.key, neck.key+"+")) {
							continue
						}
						for _, gem := range gems {
							changes := append([]GearChange(nil), set.changes...)
							changes[0].GemIDs = []int{gem}
							jobs = append(jobs, pairSelection{key: fmt.Sprintf("%s/%d", set.key, gem), changes: changes})
						}
					}
					expected := 75
					if mode == "empty" {
						expected *= 6
					}
					if len(jobs) != expected {
						t.Fatal(len(jobs))
					}
					file := "sockets." + mode + "." + neck.key[len("auction:"):] + ".json"
					measureSockets(t, binary, actor, jobs, mode, sources, filepath.Join(dir, file))
				})
			}
		})
	}
	if hosts != 4 {
		t.Fatal(hosts)
	}
}

func socketPairGems(t *testing.T, sources []string) ([]int, []string) {
	t.Helper()
	raw, err := os.ReadFile("../../../reports/2026-11-16/auction-live-enhanced-performance/neck100-v3-serial-checkpoint.json")
	if err != nil {
		t.Fatal(err)
	}
	var checkpoint struct {
		Stage struct {
			Quotes struct{ Prices map[string]json.RawMessage }
		}
	}
	if err = json.Unmarshal(raw, &checkpoint); err != nil {
		t.Fatal(err)
	}
	var gems []int
	for key := range checkpoint.Stage.Quotes.Prices {
		id, err := strconv.Atoi(key)
		if err != nil || id <= 0 {
			t.Fatal(key)
		}
		gems = append(gems, id)
	}
	sort.Ints(gems)
	if len(gems) != 75 {
		t.Fatal(len(gems))
	}
	sources = append(sources, fmt.Sprintf("%x", sha256.Sum256(raw)))
	return gems, sources
}
func measureSockets(t *testing.T, binary string, actor SimulationInput, jobs []pairSelection, mode string, sources []string, path string) {
	t.Helper()
	expected := len(jobs)
	scores := measurePairs(t, binary, actor, jobs, 10)
	if len(scores) != expected {
		t.Fatal(len(scores))
	}
	out := struct {
		Sources []string                    `json:"sources"`
		Mode    string                      `json:"mode"`
		Scores  map[string]batchMeasurement `json:"scores"`
	}{sources, mode, scores}
	data, err := json.Marshal(out)
	if err != nil {
		t.Fatal(err)
	}

	if err = os.WriteFile(path, data, 0600); err != nil {
		t.Fatal(err)
	}
}
func TestEversongOwnedSockets(t *testing.T) {
	binary, dir := os.Getenv("GILDRA_ROTATION_SIMC"), os.Getenv("GILDRA_EVERSONG_REPLAY")
	if binary == "" || dir == "" {
		t.Skip("requires native SimC and prepared Eversong slices")
	}
	_, sets, sources := pairInputs(t, dir)
	_, actor := readEversongInput(t, dir, "neck100-v3")
	actor.Precision = auctionFinalistPrecision
	gems, sources := socketPairGems(t, sources)
	var equipment struct {
		Items []armoryItem `json:"equipped_items"`
	}
	if err := json.Unmarshal(actor.Armory.Equipment, &equipment); err != nil {
		t.Fatal(err)
	}
	var host int
	for _, item := range equipment.Items {
		if item.Slot.Type == "NECK" && len(item.Sockets) == 1 && item.Sockets[0].Item == nil {
			host = item.Item.ID
		}
	}
	if host != 273781 {
		t.Fatal("missing empty equipped socket")
	}
	var jobs []pairSelection
	zero := 0
	for _, set := range sets {
		if len(set.changes) > 0 && set.changes[0].Slot != "shoulder" {
			continue
		}
		for _, gem := range gems {
			edit := ownedEdit{SlotType: "NECK", ItemID: host, Gems: []ownedGemEdit{{Index: &zero, ItemID: gem}}}
			jobs = append(jobs, pairSelection{key: fmt.Sprintf("%s/%d", set.key, gem), changes: set.changes, owned: []ownedEdit{edit}})
		}
	}
	if len(jobs) != 450 {
		t.Fatal(len(jobs))
	}
	measureSockets(t, binary, actor, jobs, "owned", sources, filepath.Join(dir, "sockets.owned.json"))
}
