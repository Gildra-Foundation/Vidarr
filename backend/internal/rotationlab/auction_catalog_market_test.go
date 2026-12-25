package rotationlab

import (
	"context"
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"io"
	"maps"
	"os"
	"path/filepath"
	"slices"
	"testing"
	"time"
)

// Offline metadata only. Never feed uncorroborated values to combat or
// treat success here as a Blizzard reference or a validated item effect.
func TestCatalogMarketMetadata(t *testing.T) {
	dir, binary := os.Getenv("GILDRA_CATALOG_AUDIT"), os.Getenv("GILDRA_ROTATION_SIMC")
	if dir == "" || binary == "" {
		t.Skip("requires prepare-native and patched SimC")
	}
	engine, err := os.Open(binary)
	if err != nil {
		t.Fatal(err)
	}
	defer engine.Close()
	digest := sha256.New()
	if _, err = io.Copy(digest, engine); err != nil {
		t.Fatal(err)
	}
	build := fmt.Sprintf("%x", digest.Sum(nil))
	admit := variantProbeSlots(3)
	// Gear probes require no combat rotation or armory donor.
	for _, spec := range slices.Sorted(maps.Keys(supportedSpecs)) {
		t.Run(spec, func(t *testing.T) {
			admit(t)
			e := SimCEngine{binary: binary, timeout: time.Minute, limit: make(chan struct{}, 1)}
			for _, snapshot := range []string{"eu-20261225-0622", "us-20261225-0018"} {
				t.Run(snapshot, func(t *testing.T) {
					prefix := filepath.Join(dir, snapshot+"."+spec)
					data, err := os.ReadFile(prefix + ".input.json")
					if err != nil {
						t.Fatal(err)
					}
					var input GearVariantRequest
					if err = json.Unmarshal(data, &input); err != nil || input.Spec != spec || input.CharacterLevel != 90 || len(input.Variants) == 0 {
						t.Fatal("invalid catalog input")
					}
					folder := prefix + ".pages"
					if err = os.MkdirAll(folder, 0700); err != nil {
						t.Fatal(err)
					}
					source := fmt.Sprintf("%x", sha256.Sum256(data))
					seen := map[string]bool{}
					rejected, reused := 0, 0
					for start := 0; start < len(input.Variants); start += maxVariantBatchSize {
						page := input
						page.Variants = input.Variants[start:min(start+maxVariantBatchSize, len(input.Variants))]
						path := filepath.Join(folder, fmt.Sprintf("%05d.json", start))
						probe := ""
						if input.Spec == "frost-death-knight" {
							probe = "isolated-main-hand-v1"
						}
						cache := struct {
							RawStats int                 `json:"rawStatsVersion"`
							Probe    string              `json:"probe,omitempty"`
							Build    string              `json:"build"`
							Source   string              `json:"source"`
							Result   GearVariantResponse `json:"result"`
						}{}
						raw, readErr := os.ReadFile(path)
						if readErr != nil && !os.IsNotExist(readErr) {
							t.Fatal(readErr)
						}
						hit := readErr == nil && json.Unmarshal(raw, &cache) == nil && cache.RawStats == 2 && cache.Probe == probe && cache.Build == build && cache.Source == source
						if hit {
							reused += len(page.Variants)
						} else {
							cache.RawStats = 2
							cache.Probe, cache.Build, cache.Source = probe, build, source
							cache.Result, err = e.ResolveGearVariants(context.Background(), page)
							if err != nil {
								t.Fatalf("offset %d: %v", start, err)
							}
						}
						if len(cache.Result.Variants) != len(page.Variants) {
							t.Fatal("invalid page length")
						}
						for i, v := range cache.Result.Variants {
							req := page.Variants[i]
							if v.Key != req.Key || seen[v.Key] || v.ItemID != req.Change.ItemID {
								t.Fatalf("invalid row %d", start+i)
							}
							seen[v.Key] = true
							if v.Error != "" {
								rejected++
								continue
							}
							if cache.Result.Engine != "SimulationCraft 1210-01 · 18428cd" || v.MetadataVersion != 3 || v.ItemLevel <= 0 {
								t.Fatalf("invalid native result %d: %s v%d ilvl %d", start+i, cache.Result.Engine, v.MetadataVersion, v.ItemLevel)
							}
						}
						if !hit {
							raw, err = json.Marshal(cache)
							if err != nil {
								t.Fatal(err)
							}
							if err = os.WriteFile(path+".tmp", raw, 0600); err != nil {
								t.Fatal(err)
							}
							if err = os.Rename(path+".tmp", path); err != nil {
								t.Fatal(err)
							}
						}
					}
					if rejected == len(input.Variants) {
						t.Fatal("no item resolved for this specialization")
					}
					t.Logf("%s %s total %d rejected %d reused %d", spec, snapshot, len(seen), rejected, reused)
				})
			}
		})
	}
}
