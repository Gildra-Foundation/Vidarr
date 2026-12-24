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

// Replay the original physical necklace + gem combinations on the M20 actor.
func TestEversongGems(t *testing.T) {
	binary, dir := os.Getenv("GILDRA_ROTATION_SIMC"), os.Getenv("GILDRA_EVERSONG_REPLAY")
	if binary == "" || dir == "" {
		t.Skip("requires native SimC and prepared Eversong slices")
	}
	fixture, in := readEversongInput(t, dir, "neck100-v3")
	in.Precision = auctionFinalistPrecision
	raw, err := os.ReadFile("../../../reports/2026-11-16/auction-live-enhanced-performance/neck100-v3-gem-costs.json")
	if err != nil {
		t.Fatal(err)
	}
	var archive struct {
		Rows []struct {
			MechanicalKey string
			GearChanges   []GearChange
			Simulation    struct{ DPS float64 }
		}
	}
	if err = json.Unmarshal(raw, &archive); err != nil || len(archive.Rows) != 53 {
		t.Fatalf("invalid gem archive: %v", err)
	}
	e := SimCEngine{binary: binary, auctionBinary: binary, iterations: 100, timeout: 180 * time.Second, limit: make(chan struct{}, 1)}
	out := struct {
		SHA256 string                      `json:"sha256"`
		Scores map[string]batchMeasurement `json:"scores"`
	}{fixture.SHA256, map[string]batchMeasurement{}}
	t.Run("batch", func(t *testing.T) {
		for lo := 0; lo < len(archive.Rows); lo += 10 {
			part := archive.Rows[lo:min(lo+10, len(archive.Rows))]
			b := simulationBatch{Base: in}
			for _, row := range part {
				if len(row.GearChanges) != 1 || len(row.GearChanges[0].GemIDs) != 1 {
					t.Fatal("missing gem")
				}
				b.Candidates = append(b.Candidates, batchCandidate{GearChanges: row.GearChanges})
			}
			scores, err := e.SimulateBatch(context.Background(), b)
			if err != nil || len(scores) != len(part) {
				t.Fatalf("combat %d: %v", lo, err)
			}
			for i, row := range part {
				out.Scores[row.MechanicalKey] = scores[i]
			}
			t.Logf("scored %d necklaces", len(out.Scores))
		}
		if len(out.Scores) != len(archive.Rows) {
			t.Fatal("duplicate key")
		}
		data, err := json.Marshal(out)
		if err != nil {
			t.Fatal(err)
		}
		if err = os.WriteFile(filepath.Join(dir, "neck100-v3.gems.json"), data, 0600); err != nil {
			t.Fatal(err)
		}
	})
	t.Run("single", func(t *testing.T) {
		data, err := os.ReadFile(filepath.Join(dir, "neck100-v3.gems.json"))
		if err != nil {
			t.Fatal(err)
		}
		if err = json.Unmarshal(data, &out); err != nil || out.SHA256 != fixture.SHA256 || len(out.Scores) != len(archive.Rows) {
			t.Fatal("missing or stale gem scores")
		}
		sort.SliceStable(archive.Rows, func(i, j int) bool { return archive.Rows[i].Simulation.DPS > archive.Rows[j].Simulation.DPS })
		old := archive.Rows[0].MechanicalKey
		sort.SliceStable(archive.Rows, func(i, j int) bool {
			return out.Scores[archive.Rows[i].MechanicalKey].DPSMean > out.Scores[archive.Rows[j].MechanicalKey].DPSMean
		})
		for i, row := range archive.Rows {
			if i >= 5 && row.MechanicalKey != old {
				continue
			}
			in.GearChanges = row.GearChanges
			in.SkipBaseline = true
			score, err := e.Simulate(context.Background(), in)
			if err != nil {
				t.Fatal(err)
			}
			batch := out.Scores[row.MechanicalKey]
			t.Logf("rank=%d gem=%d batch=%.4f single=%.4f", i+1, row.GearChanges[0].GemIDs[0], batch.DPSMean, score.DPSMean)
			if score.DPSMean != batch.DPSMean || score.DPSError != batch.DPSError {
				t.Errorf("different results for %s", row.MechanicalKey)
			}
		}
	})
}
