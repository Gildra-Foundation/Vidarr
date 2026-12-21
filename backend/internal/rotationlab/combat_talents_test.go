package rotationlab

import (
	"context"
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

// Override a single talent in the public actor only. Use the same sanitized
// profile and compiled APL as the worker for both halves of each measurement.
func TestRetailTalentButtons(t *testing.T) {
	binary, dir := os.Getenv("GILDRA_ROTATION_SIMC"), os.Getenv("GILDRA_MID2_DIR")
	if binary == "" || dir == "" {
		t.Skip("set GILDRA_ROTATION_SIMC and GILDRA_MID2_DIR")
	}
	e := SimCEngine{binary: binary, auctionBinary: binary, profileDir: dir, iterations: 30}
	for spec, buttons := range retailTestCatalog() {
		for _, button := range buttons {
			t.Run(spec+"/"+button.Key, func(t *testing.T) {
				key := strings.ReplaceAll(button.Key, "-", "_")
				i := furyInput(button.Key)
				i.Armory = nil
				i.TalentLoadout = ""
				i.Precision = ""
				i.Spec = spec
				i.CombatPolicy.Spec = spec
				i.FightLengthSeconds = 60
				for _, other := range buttons {
					if other.Key != button.Key {
						i.CombatPolicy.Rules = append(i.CombatPolicy.Rules, CombatRule{Ability: other.Key})
					}
				}
				root := t.TempDir()
				profile, err := e.profileForInput(i, root)
				if err != nil {
					t.Fatal(err)
				}
				// Removing Frost Strike while leaving its dependents selected
				// is not a valid build. Use the same starter tree for both arms.
				if key == "frost_strike" {
					raw, err := os.ReadFile(profile)
					if err != nil {
						t.Fatal(err)
					}
					lines := strings.Split(string(raw), "\n")
					for idx, line := range lines {
						if strings.HasPrefix(line, "talents=") {
							lines[idx] = "spec_talents=howling_blast:1"
						}
					}
					profile = filepath.Join(root, "starter.simc")
					if err = os.WriteFile(profile, []byte(strings.Join(lines, "\n")), 0600); err != nil {
						t.Fatal(err)
					}
				}
				ranks := []string{"excluded"}
				if button.TalentNode != 0 {
					ranks = []string{"1", "0", "excluded"}
				}
				for _, rank := range ranks {
					level := rank
					if rank == "excluded" {
						level = "1"
						i.CombatPolicy.Rules = i.CombatPolicy.Rules[1:]
					}
					path := filepath.Join(root, "report-"+rank+".json")
					args := e.arguments(i, path, profile)
					if button.TalentNode != 0 {
						args = append(args, "spec_talents+=/"+key+":"+level)
					}
					ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
					defer cancel()
					if out, err := exec.CommandContext(ctx, binary, args...).CombinedOutput(); err != nil {
						t.Fatalf("rank %s %v %.300s", rank, err, out)
					}
					payload, err := os.ReadFile(path)
					if err != nil {
						t.Fatal(err)
					}
					var report simcReport
					if err = json.Unmarshal(payload, &report); err != nil || len(report.Sim.Players) == 0 {
						t.Fatalf("invalid player report: %v", err)
					}
					p := report.Sim.Players[0]
					count := 0.0
					for _, s := range p.Stats {
						if s.Name == key || (key == "bloodthirst" && s.Name == "bloodbath") || (key == "raging_blow" && s.Name == "crushing_blow") {
							count += s.NumExecutes.Mean
						}
					}
					t.Logf("trait %s %s %d rank %s casts %.3f dps %.3f", spec, key, button.TalentNode, rank, count, p.CollectedData.DPS.Mean)
					if (count > 0) != (rank == "1" || rank == "0" && button.BaseSpell != 0) {
						t.Errorf("unexpected cast count at rank %s", rank)
					}
				}
			})
		}
	}
}

func retailTestCatalog() map[string][]gearButton {
	catalog := map[string][]gearButton{
		"fury-warrior": {{Key: "recklessness"}, {Key: "avatar"}, {Key: "bloodthirst"}, {Key: "raging-blow"}, {Key: "rampage"}, {Key: "whirlwind"}, {Key: "execute"}},
	}
	for spec, buttons := range builds {
		catalog[spec] = buttons
	}
	return catalog
}

func TestRetailGeneratorRequirements(t *testing.T) {
	tested := 0
	for spec, buttons := range builds {
		for _, button := range buttons {
			if button.Generator == "" {
				continue
			}
			tested++
			for _, mode := range []string{"set", "priority"} {
				i := furyInput(button.Key)
				i.Spec = spec
				i.CombatPolicy.Spec = spec
				i.CombatPolicy.Mode = mode
				if ValidateInput(i) == nil {
					t.Errorf("%s without generator accepted", button.Key)
				}
				i.CombatPolicy.Rules = append(i.CombatPolicy.Rules, CombatRule{Ability: button.Generator})
				if err := ValidateInput(i); err != nil {
					t.Errorf("%s + %s: %v", button.Key, button.Generator, err)
				}
			}
		}
	}
	if tested != 5 {
		t.Fatal(tested)
	}
}

func TestRetailSingleActions(t *testing.T) {
	binary, dir := os.Getenv("GILDRA_ROTATION_SIMC"), os.Getenv("GILDRA_MID2_DIR")
	if binary == "" || dir == "" {
		t.Skip("set GILDRA_ROTATION_SIMC and GILDRA_MID2_DIR")
	}
	e := SimCEngine{binary: binary, auctionBinary: binary, profileDir: dir, iterations: 30, timeout: 15 * time.Second}
	for spec, buttons := range retailTestCatalog() {
		for _, button := range buttons {
			t.Run(spec+"/"+button.Key, func(t *testing.T) {
				for _, mode := range []string{"set", "priority"} {
					i := furyInput(button.Key)
					i.Spec = spec
					i.Armory = nil
					i.TalentLoadout = ""
					i.Precision = ""
					i.CombatPolicy.Spec = spec
					i.CombatPolicy.Mode = mode
					i.FightLengthSeconds = 120
					measure := func(tag string) float64 {
						// Read the raw report for the intentionally incomplete control, even
						// when its DPS is zero and the normal worker would reject the result.
						payload, err := e.runReport(context.Background(), i, nil)
						if err != nil {
							t.Fatal(err)
						}
						var report simcReport
						if err = json.Unmarshal(payload, &report); err != nil || len(report.Sim.Players) == 0 {
							t.Fatalf("invalid report: %v", err)
						}
						p := report.Sim.Players[0]
						count := 0.0
						for _, s := range p.Stats {
							if s.Name == strings.ReplaceAll(button.Key, "-", "_") {
								count += s.NumExecutes.Mean
							}
						}
						t.Logf("%s %s %s %s seconds %d casts %.3f dps %.3f", tag, spec, button.Key, mode, i.FightLengthSeconds, count, p.CollectedData.DPS.Mean)
						return count
					}
					solo := measure("solo")
					if button.Generator == "" {
						// Avatar is not learned by the reference character.
						if solo == 0 && button.Key != "avatar" {
							t.Error("unexpected idle action", mode)
						}
						continue
					}
					if solo != 0 {
						t.Error("revisit generator requirement", mode)
					}
					i.FightLengthSeconds = 600
					if measure("solo") != 0 {
						t.Error("unexpected passive generation", mode)
					}
					i.CombatPolicy.Rules = append(i.CombatPolicy.Rules, CombatRule{Ability: button.Generator})
					for _, seconds := range []int{30, 120, 600} {
						i.FightLengthSeconds = seconds
						if measure("paired") == 0 {
							t.Error("generator failed", mode, seconds)
						}
					}
				}
			})
		}
	}
}
