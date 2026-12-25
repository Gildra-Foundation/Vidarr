package rotationlab

import (
	"context"
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strconv"
	"testing"
	"time"
)

// M41. Both plain and tracked decks occur on the market. Probe both forms.
var marketDecks = map[int]int{245750: 1244254, 245829: 1245050, 245846: 1245051, 245855: 1245001}
var marketDriver = regexp.MustCompile(`Initializing item-based special effect .*? type=(equip|use) source=item driver=([0-9]+)\b`)

func checkDeckDrivers(t *testing.T, e *SimCEngine, in SimulationInput) {
	t.Helper()
	dir := t.TempDir()
	profile, err := e.profileForInput(in, dir)
	if err != nil {
		t.Fatal(err)
	}
	probe := func(item string) map[string]int {
		log := filepath.Join(dir, "debug.txt")
		ctx, cancel := context.WithTimeout(context.Background(), time.Minute)
		defer cancel()
		args := e.arguments(in, filepath.Join(dir, "report.json"), profile)
		args = append(args, "iterations=2", "max_time=1", "debug=1", "output="+log, "trinket2=empty", "trinket1="+item)
		cmd := exec.CommandContext(ctx, e.binary, args...)
		cmd.Dir = dir
		if data, err := cmd.CombinedOutput(); err != nil {
			t.Fatalf("probe %s: %v %.300s", item, err, data)
		}
		data, err := os.ReadFile(log)
		if err != nil {
			t.Fatal(err)
		}
		found := map[string]int{}
		for _, match := range marketDriver.FindAllSubmatch(data, -1) {
			found[string(match[1])+":"+string(match[2])]++
		}
		return found
	}
	baseline := probe("empty")
	for id, spell := range marketDecks {
		suffixes := []string{""}
		if id != 245855 {
			suffixes = append(suffixes, ",bonus_id=13669")
		}
		for _, suffix := range suffixes {
			found := probe(fmt.Sprintf(",id=%d%s", id, suffix))
			for name, count := range baseline {
				found[name] -= count
			}
			found["equip:"+strconv.Itoa(spell)]--
			for key, n := range found {
				if n != 0 {
					t.Fatalf("unexpected driver delta for %d: %s %d", id, key, n)
				}
			}
		}
	}
}

func TestAuctionMarketReplay(t *testing.T) {
	dir, binary, phase := os.Getenv("GILDRA_ROLE_MARKET"), os.Getenv("GILDRA_ROTATION_SIMC"), os.Getenv("GILDRA_ROLE_PHASE")
	if dir == "" || binary == "" || phase == "" {
		t.Skip("requires staged role market replay")
	}
	admit := variantProbeSlots(5)
	for _, row := range auctionArmoryControls(t) {
		t.Run(row.Spec, func(t *testing.T) {
			admit(t)
			e := SimCEngine{binary: binary, auctionBinary: binary, iterations: 100, timeout: 180 * time.Second, limit: make(chan struct{}, 1)}
			in := row.input(t)
			if phase != "metadata" {
				measureMarketDecks(t, &e, in, row, dir, phase)
				return
			}
			req := GearVariantRequest{Spec: row.Spec, CharacterLevel: 90}
			for _, id := range []int{245750, 245829, 245846, 245855} {
				change := GearChange{Slot: "trinket1", ItemID: id}
				req.Variants = append(req.Variants, GearVariantInput{Key: strconv.Itoa(id), Change: change})
				if id != 245855 {
					change.BonusIDs = []int{13669}
					req.Variants = append(req.Variants, GearVariantInput{Key: strconv.Itoa(id) + "-ref", Change: change})
				}
			}
			result, err := e.ResolveGearVariants(context.Background(), req)
			if err != nil || len(result.Variants) != len(req.Variants) {
				t.Fatalf("metadata: %v", err)
			}
			for i, v := range result.Variants {
				if v.Error != "" || v.ItemID != req.Variants[i].Change.ItemID || v.Key != req.Variants[i].Key || v.NativeNoItemEffects || v.InventoryType != 12 {
					t.Fatalf("invalid variant %+v", v)
				}
			}
			checkDeckDrivers(t, &e, in)
			data, err := json.Marshal(result.Variants)
			if err != nil {
				t.Fatal(err)
			}
			if err = os.WriteFile(filepath.Join(dir, row.Spec+".metadata.json"), data, 0600); err != nil {
				t.Fatal(err)
			}
		})
	}
}

type deckRequest struct {
	Key     string       `json:"key"`
	Changes []GearChange `json:"gearChanges"`
}

func measureMarketDecks(t *testing.T, e *SimCEngine, in SimulationInput, row auctionArmoryControl, dir, phase string) {
	t.Helper()
	var plan struct {
		Profile  string
		Spec     int
		Requests []deckRequest
	}
	prefix := filepath.Join(dir, in.Spec+"."+phase)
	data, err := os.ReadFile(prefix + "-input.json")
	if err != nil {
		t.Fatal(err)
	}
	actor, err := json.Marshal(row)
	if err != nil {
		t.Fatal(err)
	}
	if err = json.Unmarshal(data, &plan); err != nil || plan.Profile != fmt.Sprintf("%x", sha256.Sum256(actor)) || plan.Spec != row.ID || len(plan.Requests) == 0 || plan.Requests[0].Key != "+" || len(plan.Requests[0].Changes) != 0 {
		t.Fatal("invalid replay plan")
	}
	switch phase {
	case "full":
		in.Precision = auctionFinalistPrecision
	case "confirm", "holdout":
		in.Precision = auctionConfirmPrecision
	default:
		t.Fatal("unknown phase")
	}
	output := struct {
		SHA    string                      `json:"sha256"`
		Scores map[string]batchMeasurement `json:"scores"`
	}{fmt.Sprintf("%x", sha256.Sum256(data)), map[string]batchMeasurement{}}
	ctx := context.Background()
	record := func(key string, m batchMeasurement) {
		if _, exists := output.Scores[key]; exists || !(m.DPSMean > 0) || !(m.DPSError >= 0) || m.Iterations != e.iterationBudget(in) || m.Confidence != 95 || healerDamageModels[in.Spec].limited() && !m.ModelWarning {
			t.Fatalf("invalid result %s %+v", key, m)
		}
		output.Scores[key] = m
	}
	groups := map[string][]deckRequest{}
	for _, r := range plan.Requests {
		if phase != "full" || r.Key == "+" {
			single := in
			single.GearChanges = r.Changes
			res, err := e.Simulate(ctx, single)
			if err != nil {
				t.Fatalf("%s: %v", r.Key, err)
			}
			record(r.Key, batchMeasurement{DPSMean: res.DPSMean, DPS: res.DPS, DPSError: res.DPSError, Iterations: res.Iterations, Confidence: res.Confidence, Engine: res.Engine, ModelWarning: res.ModelWarning})
			continue
		}
		slots := ""
		for _, g := range r.Changes {
			slots += g.Slot
		}
		groups[slots] = append(groups[slots], r)
	}
	for _, group := range groups {
		for len(group) > 0 {
			part := group[:min(len(group), 8)]
			group = group[len(part):]
			batch := simulationBatch{Base: in}
			for _, r := range part {
				batch.Candidates = append(batch.Candidates, batchCandidate{GearChanges: r.Changes})
			}
			results, err := e.SimulateBatch(ctx, batch)
			if err != nil || len(results) != len(part) {
				t.Fatalf("batch %s: %v", part[0].Key, err)
			}
			for i, m := range results {
				record(part[i].Key, m)
			}
		}
	}
	raw, err := json.Marshal(output)
	if err != nil {
		t.Fatal(err)
	}
	if err = os.WriteFile(prefix+".json", raw, 0600); err != nil {
		t.Fatal(err)
	}
}
