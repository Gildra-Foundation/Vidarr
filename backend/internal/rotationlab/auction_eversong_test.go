package rotationlab

import (
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"sort"
	"testing"
	"time"
)

type archivedVariant struct {
	GearVariantInput
	Level int
}

type archivedScore struct {
	Native    GearVariantMetadata `json:"native"`
	Candidate *batchMeasurement   `json:"candidate,omitempty"`
	Finalist  *batchMeasurement   `json:"finalist,omitempty"`
}

type eversongInput struct {
	SHA256, Spec, Talents      string
	Equipment, Specializations json.RawMessage
	Variants                   []archivedVariant
}

func eversongMeasurement(score SimulationResult) batchMeasurement {
	return batchMeasurement{DPSMean: score.DPSMean, DPSError: score.DPSError, Iterations: score.Iterations,
		Engine: score.Engine, ModelWarning: score.ModelWarning, Confidence: score.Confidence, DPS: score.DPS}
}

func readEversongInput(t *testing.T, dir, name string) (eversongInput, SimulationInput) {
	t.Helper()
	var fixture eversongInput
	data, err := os.ReadFile(filepath.Join(dir, name+".input.json"))
	if err != nil {
		t.Fatal(err)
	}
	if err = json.Unmarshal(data, &fixture); err != nil || fixture.Spec != "fury-warrior" || len(fixture.Variants) == 0 {
		t.Fatalf("invalid input: %v", err)
	}
	in := nativeGearInput(t)
	in.TalentLoadout = fixture.Talents
	in.Armory.Specializations = fixture.Specializations
	in.Armory.Equipment = fixture.Equipment
	in.Armory.Profile = json.RawMessage(`{"name":"Replay","level":90,"character_class":{"id":1},"race":{"id":1},"realm":{"name":"Control"},"active_spec":{"id":72},"specializations":{"href":"local"},"equipment":{"href":"local"}}`)
	in.Precision = auctionCandidatePrecision
	return fixture, in
}

// Run after scripts/replay-auction-eversong.mjs. Only historical options
// enter combat. Metadata on unmatched lots cannot prove their eligibility.
func TestEversongReplay(t *testing.T) {
	binary, dir := os.Getenv("GILDRA_ROTATION_SIMC"), os.Getenv("GILDRA_EVERSONG_REPLAY")
	if binary == "" || dir == "" {
		t.Skip("requires native SimC and prepared Eversong slices")
	}
	for _, name := range []string{"finger10000", "neck10000", "shoulder500", "neck100-v3"} {
		name := name
		t.Run(name, func(t *testing.T) {
			t.Parallel()
			e := SimCEngine{binary: binary, auctionBinary: binary, iterations: 100, timeout: 180 * time.Second, limit: make(chan struct{}, 1)}
			fixture, in := readEversongInput(t, dir, name)
			ctx := context.Background()
			out := struct {
				SHA256   string                      `json:"sha256"`
				Baseline map[string]batchMeasurement `json:"baseline"`
				Scores   map[string]*archivedScore   `json:"scores"`
			}{fixture.SHA256, map[string]batchMeasurement{}, map[string]*archivedScore{}}
			save := func() {
				raw, err := json.Marshal(out)
				if err != nil {
					t.Fatal(err)
				}
				if err := os.WriteFile(filepath.Join(dir, name+".scores.json"), raw, 0600); err != nil {
					t.Fatal(err)
				}
			}
			var accepted []archivedVariant
			for lo := 0; lo < len(fixture.Variants); lo += maxVariantBatchSize {
				req := GearVariantRequest{Spec: fixture.Spec, CharacterLevel: 90}
				part := fixture.Variants[lo:min(lo+maxVariantBatchSize, len(fixture.Variants))]
				for _, v := range part {
					req.Variants = append(req.Variants, v.GearVariantInput)
				}
				result, err := e.ResolveGearVariants(ctx, req)
				if err != nil || len(result.Variants) != len(part) {
					t.Fatalf("resolve: %v", err)
				}
				for i, row := range result.Variants {
					v := part[i]
					if v.Key != row.Key || v.Change.ItemID != row.ItemID || out.Scores[v.Key] != nil {
						t.Fatal("unbound metadata")
					}
					out.Scores[v.Key] = &archivedScore{Native: row}
					if v.Level != 0 {
						if row.Error != "" || row.ItemLevel != v.Level {
							t.Fatalf("archived option %s no longer verified", v.Key)
						}
						accepted = append(accepted, v)
					}
				}
			}
			save()
			t.Logf("%s variants=%d admitted=%d", name, len(out.Scores), len(accepted))
			if len(accepted) == 0 {
				t.Fatal("no verified variants")
			}
			for _, prec := range []string{auctionCandidatePrecision, auctionFinalistPrecision} {
				in.Precision = prec
				base, err := e.Simulate(ctx, in)
				if err != nil {
					t.Fatal(err)
				}
				out.Baseline[prec] = eversongMeasurement(base)
				for lo := 0; lo < len(accepted); lo += 10 {
					part := accepted[lo:min(lo+10, len(accepted))]
					b := simulationBatch{Base: in}
					for _, v := range part {
						b.Candidates = append(b.Candidates, batchCandidate{GearChanges: []GearChange{v.Change}})
					}
					scores, err := e.SimulateBatch(ctx, b)
					if err != nil || len(scores) != len(part) {
						t.Fatalf("combat %d: %v", lo, err)
					}
					for i, v := range part {
						score := out.Scores[v.Key]
						if prec == auctionCandidatePrecision {
							score.Candidate = &scores[i]
						} else {
							score.Finalist = &scores[i]
						}
					}
					save()
				}
				t.Logf("%s %s baseline=%.3f", name, prec, base.DPSMean)
			}
		})
	}
}

// A controlled second baseline for testing the purchase branch. Removing
// the old slot must produce the same equipped actor after the replacement.
func TestEversongBareSlot(t *testing.T) {
	binary, dir := os.Getenv("GILDRA_ROTATION_SIMC"), os.Getenv("GILDRA_EVERSONG_REPLAY")
	if binary == "" || dir == "" {
		t.Skip("requires native SimC and prepared Eversong slices")
	}
	for _, name := range []string{"finger10000", "neck10000", "shoulder500", "neck100-v3"} {
		name := name
		t.Run(name, func(t *testing.T) {
			t.Parallel()
			fixture, in := readEversongInput(t, dir, name)
			var stored struct {
				SHA256 string
				Scores map[string]archivedScore
			}
			raw, err := os.ReadFile(filepath.Join(dir, name+".scores.json"))
			if err != nil {
				t.Fatal(err)
			}
			if err = json.Unmarshal(raw, &stored); err != nil || stored.SHA256 != fixture.SHA256 {
				t.Fatal("missing or stale reference scores")
			}
			var ranked []archivedVariant
			for _, v := range fixture.Variants {
				if v.Level == 0 {
					continue
				}
				if stored.Scores[v.Key].Candidate == nil {
					t.Fatal("incomplete screen")
				}
				ranked = append(ranked, v)
			}
			if len(ranked) < 5 {
				t.Fatal("not enough variants for top five")
			}
			sort.SliceStable(ranked, func(i, j int) bool {
				return stored.Scores[ranked[i].Key].Candidate.DPSMean > stored.Scores[ranked[j].Key].Candidate.DPSMean
			})
			var equipment struct {
				Items []json.RawMessage `json:"equipped_items"`
			}
			if err = json.Unmarshal(fixture.Equipment, &equipment); err != nil {
				t.Fatal(err)
			}
			keep := equipment.Items[:0]
			for _, item := range equipment.Items {
				var v struct{ Slot struct{ Type string } }
				if err = json.Unmarshal(item, &v); err != nil {
					t.Fatal(err)
				}
				if ownedSimCSlot(v.Slot.Type) != ranked[0].Change.Slot {
					keep = append(keep, item)
				}
			}
			if len(keep)+1 != len(equipment.Items) {
				t.Fatal("missing equipped slot")
			}
			equipment.Items = keep
			in.Armory.Equipment, err = json.Marshal(equipment)
			if err != nil {
				t.Fatal(err)
			}
			e := SimCEngine{binary: binary, auctionBinary: binary, iterations: 100, timeout: 120 * time.Second, limit: make(chan struct{}, 1)}
			ctx := context.Background()
			out := map[string]map[string]batchMeasurement{}
			for _, precision := range []string{auctionCandidatePrecision, auctionFinalistPrecision} {
				in.Precision = precision
				out[precision] = map[string]batchMeasurement{}
				for i := -1; i < 5; i++ {
					key := "baseline"
					single := in
					if i >= 0 {
						key = ranked[i].Key
						single.GearChanges = []GearChange{ranked[i].Change}
					}
					score, err := e.Simulate(ctx, single)
					if err != nil {
						t.Fatal(err)
					}
					out[precision][key] = eversongMeasurement(score)
				}
			}
			payload, err := json.Marshal(struct {
				SHA256  string                                 `json:"sha256"`
				Results map[string]map[string]batchMeasurement `json:"results"`
			}{fixture.SHA256, out})
			if err != nil {
				t.Fatal(err)
			}
			if err = os.WriteFile(filepath.Join(dir, name+".bare.json"), payload, 0600); err != nil {
				t.Fatal(err)
			}
		})
	}
}
