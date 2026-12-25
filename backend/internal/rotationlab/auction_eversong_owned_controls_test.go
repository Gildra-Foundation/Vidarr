package rotationlab

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"testing"
	"time"
)

// Compare the batch API against standalone Armory imports. Recheck every
// quoted gem at confirmation precision so the five leaders can be evaluated
// against purchases that did not make the shortlist.
func TestEversongOwnedControls(t *testing.T) {
	binary, dir := os.Getenv("GILDRA_ROTATION_SIMC"), os.Getenv("GILDRA_EVERSONG_REPLAY")
	if binary == "" || dir == "" {
		t.Skip("requires native SimC and prepared Eversong slices")
	}
	_, _, sources := pairInputs(t, dir)
	_, actor := readEversongInput(t, dir, "neck100-v3")
	ids, sources := socketPairGems(t, sources)
	raw, err := os.ReadFile(filepath.Join(dir, "sockets.owned.json"))
	if err != nil {
		t.Fatal(err)
	}
	var batch struct {
		Sources []string
		Mode    string
		Scores  map[string]batchMeasurement
	}
	if err = json.Unmarshal(raw, &batch); err != nil || batch.Mode != "owned" || len(batch.Sources) != len(sources) {
		t.Fatal("missing owned scores")
	}
	for i, v := range sources {
		if batch.Sources[i] != v {
			t.Fatal("snapshot changed")
		}
	}
	prior := func(id int) batchMeasurement { return batch.Scores["/"+strconv.Itoa(id)] }
	sort.SliceStable(ids, func(i, j int) bool { return prior(ids[i]).DPSMean > prior(ids[j]).DPSMean })
	ids = append([]int{0}, ids...)
	results := make([]batchMeasurement, len(ids))
	t.Run("armory", func(t *testing.T) {
		for i, id := range ids {
			i, id := i, id
			t.Run(fmt.Sprint(id), func(t *testing.T) {
				t.Parallel()
				if id != 0 && prior(id).Iterations != 750 {
					t.Fatal("missing finalist")
				}
				input := ownedGemInput(t, actor, id)
				e := SimCEngine{binary: binary, auctionBinary: binary, iterations: 100, timeout: 180 * time.Second, limit: make(chan struct{}, 1)}
				if i > 0 && i <= 5 {
					input.Precision = auctionFinalistPrecision
					solo, err := e.Simulate(context.Background(), input)
					if err != nil {
						t.Fatal(err)
					}
					if solo.DPSMean != prior(id).DPSMean || solo.DPSError != prior(id).DPSError {
						t.Errorf("owned batch %.5f, local_json %.5f", prior(id).DPSMean, solo.DPSMean)
					}
				}
				input.Precision = auctionConfirmPrecision
				score, err := e.Simulate(context.Background(), input)
				if err != nil {
					t.Fatal(err)
				}
				if score.Iterations != 2000 {
					t.Fatal("wrong confirmation precision")
				}
				results[i] = eversongMeasurement(score)
			})
		}
	})
	if t.Failed() {
		return
	}
	out := struct {
		Sources []string                 `json:"sources"`
		Scores  map[int]batchMeasurement `json:"scores"`
	}{sources, map[int]batchMeasurement{}}
	for i, id := range ids {
		out.Scores[id] = results[i]
	}
	data, err := json.Marshal(out)
	if err != nil {
		t.Fatal(err)
	}
	if err = os.WriteFile(filepath.Join(dir, "sockets.confirm.json"), data, 0600); err != nil {
		t.Fatal(err)
	}
}

func ownedGemInput(t *testing.T, actor SimulationInput, id int) SimulationInput {
	t.Helper()
	input := actor
	snapshot := *actor.Armory
	input.Armory = &snapshot
	if id != 0 {

		var gear struct {
			Items []map[string]any `json:"equipped_items"`
		}
		if err := json.Unmarshal(snapshot.Equipment, &gear); err != nil {
			t.Fatal(err)
		}
		patched := 0
		for _, item := range gear.Items {
			if item["slot"].(map[string]any)["type"] != "NECK" {
				continue
			}
			sockets := item["sockets"].([]any)
			slot := sockets[0].(map[string]any)
			if len(sockets) != 1 || slot["item"] != nil {
				t.Fatal("expected empty socket")
			}
			sockets[0] = map[string]any{"socket_type": slot["socket_type"], "item": armoryID{ID: id}}
			patched++
		}
		if patched != 1 {
			t.Fatal("missing neck")
		}
		equipment, err := json.Marshal(gear)
		if err != nil {
			t.Fatal(err)
		}
		snapshot.Equipment = equipment
	}
	return input
}

// Use a separate deterministic stream per precision, shared across items.
// Only this offline experiment overrides the normal confirmation seed.
func TestEversongSocketStreams(t *testing.T) { runSocketStreams(t, false) }

// The only pairwise significant omission in the second confirmation
// stream. Freeze the original five challengers before this follow-up.
func TestEversongSocketMiss(t *testing.T) { runSocketStreams(t, true) }

func runSocketStreams(t *testing.T, followup bool) {

	binary, dir := os.Getenv("GILDRA_ROTATION_SIMC"), os.Getenv("GILDRA_EVERSONG_REPLAY")
	if binary == "" || dir == "" {
		t.Skip("requires native SimC and prepared Eversong slices")
	}
	_, _, sources := pairInputs(t, dir)
	_, actor := readEversongInput(t, dir, "neck100-v3")
	ids, sources := socketPairGems(t, sources)
	ids = append([]int{0}, ids...)
	type stream struct {
		precision  string
		seed       int
		iterations int
	}
	runs := []stream{{auctionFinalistPrecision, 1729012401, 750}, {auctionConfirmPrecision, 1729012402, 2000}}
	if followup {
		ids = []int{240971, 240891, 240893, 240860, 240899, 240862}
		runs = []stream{{auctionConfirmPrecision, 1729012403, 10000}}
	}
	for _, run := range runs {
		scores := make([]batchMeasurement, len(ids))
		t.Run(run.precision, func(t *testing.T) {
			for i, id := range ids {
				i, id := i, id
				t.Run(strconv.Itoa(id), func(t *testing.T) {
					t.Parallel()
					input := ownedGemInput(t, actor, id)
					input.Precision = run.precision
					scores[i] = independentAuctionMeasurement(t, binary, input, run.seed, run.iterations)
				})
			}
		})
		if t.Failed() {
			return
		}
		out := struct {
			Sources []string                 `json:"sources"`
			Seed    int                      `json:"seed"`
			Scores  map[int]batchMeasurement `json:"scores"`
		}{sources, run.seed, map[int]batchMeasurement{}}
		for i, id := range ids {
			out.Scores[id] = scores[i]
		}
		raw, err := json.Marshal(out)
		if err != nil {
			t.Fatal(err)
		}
		if err = os.WriteFile(filepath.Join(dir, fmt.Sprintf("sockets.stream%d.json", run.seed)), raw, 0600); err != nil {
			t.Fatal(err)
		}
	}
}

func independentAuctionMeasurement(t *testing.T, binary string, input SimulationInput, seed, iterations int) batchMeasurement {
	t.Helper()
	e := SimCEngine{binary: binary, auctionBinary: binary}
	temp := t.TempDir()
	profile, err := e.profileForInput(input, temp)
	if err != nil {
		t.Fatal(err)
	}
	report := filepath.Join(temp, "result.json")
	args := e.arguments(input, report, profile)
	if args == nil {
		t.Fatal("invalid combat input")
	}
	var params []string
	for _, arg := range args {
		if !strings.HasPrefix(arg, "seed=") && !strings.HasPrefix(arg, "iterations=") {
			params = append(params, arg)
		}
	}
	params = append(params, fmt.Sprintf("seed=%d", seed), fmt.Sprintf("iterations=%d", iterations))
	ctx, cancel := context.WithTimeout(context.Background(), 180*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, binary, params...)
	cmd.Dir = filepath.Dir(profile)
	stderr := new(bytes.Buffer)
	cmd.Stderr = stderr
	if err := cmd.Run(); err != nil {
		t.Fatalf("%v %s", err, stderr)
	}
	warning, err := auctionStderrWarning(stderr.Bytes())
	if err != nil || warning {
		t.Fatalf("invalid model %v %s", err, stderr)
	}
	data, err := os.ReadFile(report)
	if err != nil {
		t.Fatal(err)
	}
	n := iterations
	result, err := parseSimulationBatchBudgets(input, data, 1, n, n, false)
	if err != nil {
		t.Fatal(err)
	}
	return result[0]
}
