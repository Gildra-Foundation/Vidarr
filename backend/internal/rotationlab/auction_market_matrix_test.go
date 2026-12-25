package rotationlab

import (
	"compress/gzip"
	"context"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"testing"
	"time"
)

// Verify the exact offer rather than substituting a generic item template.
func marketDeck(t *testing.T) int {
	t.Helper()
	f, err := os.Open(filepath.Join(os.Getenv("GILDRA_REGION_ARCHIVE"), "1925.json.gz"))
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	z, err := gzip.NewReader(f)
	if err != nil {
		t.Fatal(err)
	}
	defer z.Close()
	var snapshot struct {
		Auctions []struct {
			ID, Buyout, Quantity int
			Item                 map[string]json.RawMessage
		}
	}
	if err = json.NewDecoder(z).Decode(&snapshot); err != nil {
		t.Fatal(err)
	}
	for _, a := range snapshot.Auctions {
		if a.ID == 1293026939 && a.Buyout == 3999900 && a.Quantity == 1 && len(a.Item) == 1 && string(a.Item["id"]) == "245855" {
			return 245855
		}
	}
	t.Fatal("missing EU deck control from eu-20261225-0622")
	return 0
}

func TestAuctionMarketRoleMatrix(t *testing.T) {
	binary := os.Getenv("GILDRA_ROTATION_SIMC")
	if binary == "" || os.Getenv("GILDRA_REGION_ARCHIVE") == "" {
		t.Skip("requires patched SimC and EU holdout")
	}
	rows := map[string]auctionArmoryControl{}
	for _, row := range auctionArmoryControls(t) {
		rows[row.Spec] = row
	}
	if len(supportedSpecs) != 40 {
		t.Fatal("review specialization coverage")
	}
	deck := marketDeck(t)
	admit := variantProbeSlots(3)
	for spec, ref := range supportedSpecs {
		t.Run(spec, func(t *testing.T) {
			admit(t)
			ctx := context.Background()
			e := SimCEngine{binary: binary, auctionBinary: binary, iterations: 100, timeout: time.Minute, limit: make(chan struct{}, 1)}
			row, ok := rows[spec]
			if !ok {
				if spec != "holy-paladin" && spec != "mistweaver-monk" {
					t.Fatal("missing control")
				}
				in := nativeGearInput(t)
				in.Spec = spec
				in.Precision = auctionCandidatePrecision
				for _, change := range [][]GearChange{nil, {{Slot: "trinket1", ItemID: deck}}} {
					in.GearChanges = change
					if _, err := e.Simulate(ctx, in); !errors.Is(err, ErrUnsupportedCombatModel) {
						t.Fatalf("expected explicit unsupported model, got %v", err)
					}
				}
				return
			}
			in := row.input(t)
			candidates := []batchCandidate{}
			for _, slot := range []string{"trinket1", "trinket2"} {
				candidates = append(candidates, batchCandidate{GearChanges: []GearChange{{Slot: slot, ItemID: deck}}})
			}
			for _, n := range []int{100, 750} {
				if n == 750 {
					in.Precision = auctionFinalistPrecision
				}
				base, err := e.Simulate(ctx, in)
				if err != nil {
					t.Fatal(err)
				}
				groups := [][]batchCandidate{candidates}
				if n == 750 {
					groups = [][]batchCandidate{candidates[:1], candidates[1:]}
				}
				var scores []batchMeasurement
				for _, group := range groups {
					results, err := e.SimulateBatch(ctx, simulationBatch{Base: in, Candidates: group, MixedSlots: n == 100})
					if err != nil || len(results) != len(group) {
						t.Fatalf("batch: %v", err)
					}
					scores = append(scores, results...)
				}
				for _, s := range append(scores, batchMeasurement{DPSMean: base.DPSMean, DPSError: base.DPSError, Iterations: base.Iterations, ModelWarning: base.ModelWarning}) {
					if !(s.DPSMean > 0) || !(s.DPSError >= 0) || s.Iterations != n || healerDamageModels[spec].limited() && !s.ModelWarning {
						t.Fatalf("invalid result %v / %d", s.DPSMean, s.Iterations)
					}
				}
				if scores[0].DPSMean == base.DPSMean && scores[1].DPSMean == base.DPSMean {
					t.Fatal("neither replacement changed DPS")
				}
				t.Logf("market %s %s %d %.3f %.3f %.3f %t", spec, ref.Role, n, base.DPSMean, scores[0].DPSMean, scores[1].DPSMean, base.ModelWarning || scores[0].ModelWarning || scores[1].ModelWarning)
			}
		})
	}
}
