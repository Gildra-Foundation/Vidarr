package rotationlab

import (
	"context"
	"encoding/json"
	"os"
	"slices"
	"strings"
	"testing"
	"time"
)

func furyInput(keys ...string) SimulationInput {
	p := &CombatPolicy{Edition: "retail", Version: 1, Spec: "fury-warrior", Mode: "priority"}
	for _, key := range keys {
		p.Rules = append(p.Rules, CombatRule{Ability: key, Conditions: []CombatCondition{}})
	}
	return SimulationInput{Spec: p.Spec, Scenario: "single-target", Targets: 1, FightLengthSeconds: 120,
		ActionListMode: ActionListModePolicy, CombatPolicy: p,
		Armory:        &ArmorySnapshot{Profile: json.RawMessage("{}"), Specializations: json.RawMessage("{}"), Equipment: json.RawMessage("{}")},
		TalentLoadout: strings.Repeat("A", 30), Precision: auctionCandidatePrecision, marketCombat: true, auctionWeights: true}
}

func TestGearPolicyRejectsMutations(t *testing.T) {
	input := furyInput("bloodthirst", "whirlwind")
	if err := ValidateInput(input); err != nil {
		t.Fatal(err)
	}
	for _, change := range []func(*SimulationInput){
		func(i *SimulationInput) { i.CombatPolicy = nil },
		func(i *SimulationInput) { i.ActionListMode = ActionListModeNative },
		func(i *SimulationInput) { i.CombatPolicy.Rules = nil },
		func(i *SimulationInput) { i.CombatPolicy.Edition = "forever" },
		func(i *SimulationInput) { i.Spec = "arms-warrior" },
		func(i *SimulationInput) { i.CombatPolicy.Rules[0].Ability = "whirlwind" },
		func(i *SimulationInput) { i.CombatPolicy.Rules[0].Ability = "bloodthirst,if=1" },
		func(i *SimulationInput) {
			i.CombatPolicy.Rules[0].Conditions = []CombatCondition{{Kind: "rage", Op: "gte", Value: json.RawMessage("101")}}
		},
	} {
		mutated := furyInput("bloodthirst", "whirlwind")
		change(&mutated)
		if ValidateInput(mutated) == nil {
			t.Fatalf("accepted mutation %+v", mutated)
		}
	}
	e := SimCEngine{auctionBinary: "simc", warmup: &auctionWarmup{}}
	owner := strings.Repeat("a", 64)
	k, ok := e.warmKey(owner, input)
	reverse, ok2 := e.warmKey(owner, furyInput("whirlwind", "bloodthirst"))
	if !ok || !ok2 || k == reverse {
		t.Fatal("warmup ignored policy")
	}
}

func TestGearPolicySimC(t *testing.T) {
	binary := os.Getenv("GILDRA_ROTATION_SIMC")
	if binary == "" {
		t.Skip("set GILDRA_ROTATION_SIMC for native MID2 checks")
	}
	e := SimCEngine{binary: binary, auctionBinary: binary, profileDir: "profiles", iterations: 100, timeout: 30 * time.Second}
	means := map[string]float64{}
	for _, name := range []string{"native", "bloodthirst", "raging-blow", "set", "condition"} {
		i := furyInput("bloodthirst", "raging-blow", "rampage", "whirlwind")
		p := i.CombatPolicy
		switch name {
		case "native":
			i.ActionListMode = ActionListModeNative
			i.CombatPolicy = nil
		case "raging-blow":
			p.Rules[0], p.Rules[1] = p.Rules[1], p.Rules[0]
		case "set":
			p.Mode = "set"
			p.Trinkets = true
			p.Consumables = true
			p.Buffs = []string{"raid"}
			p.Rules = append(p.Rules, CombatRule{Ability: "recklessness"}, CombatRule{Ability: "avatar"}, CombatRule{Ability: "execute"})
			i.Scenario = "aoe"
			i.Targets = 3
		case "condition":
			p.Rules[0].Conditions = []CombatCondition{{Kind: "targets", Op: "gte", Value: json.RawMessage("3")}}
		}
		if err := ValidateInput(i); err != nil {
			t.Fatal(err)
		}
		// Use the sanitized public MID2 player instead of any private account.
		i.Armory = nil
		i.TalentLoadout = ""
		i.Precision = ""
		start := time.Now()
		result, err := e.run(context.Background(), i)
		if err != nil {
			t.Fatal(err)
		}
		player := result.Sim.Players[0]
		data := player.CollectedData
		counts := map[string]float64{}
		for _, s := range player.Stats {
			counts[s.Name] = s.NumExecutes.Mean
		}
		means[name] = data.DPS.Mean
		t.Logf("%s %.3f ± %.3f SE, %v, bloodthirst %.2f raging_blow %.2f", name, data.DPS.Mean, data.DPS.MeanStdDev, time.Since(start), counts["bloodthirst"], counts["raging_blow"])
		if counts["auto_attack_mh"] == 0 || data.DPS.Mean <= 0 {
			t.Fatal("missing melee")
		}
		if name == "bloodthirst" || name == "raging-blow" {
			if len(data.ActionSequence) < 2 || data.ActionSequence[1].Name != strings.ReplaceAll(name, "-", "_") {
				t.Fatal("wrong opener")
			}
			for _, k := range []string{"recklessness", "execute", "potion", "flask", "food", "augmentation"} {
				if counts[k] != 0 {
					t.Fatal("unexpected action", k)
				}
			}
		}
		if name == "set" && (counts["potion"] == 0 || counts["recklessness"] == 0) {
			t.Fatal("missing cooldown")
		}
		if name == "condition" && counts["bloodthirst"] != 0 {
			t.Fatal("ignored target count")
		}
		i.Precision = auctionCandidatePrecision
		payload, err := e.runReport(context.Background(), i, nil)
		if err != nil {
			t.Fatal(err)
		}
		rows, err := parseSimulationBatch(i, payload, 1, 100)
		if err != nil || rows[0].DPSMean != data.DPS.Mean {
			t.Fatalf("auction measurement mismatch %v %v", rows, err)
		}
	}
	if means["bloodthirst"] == means["raging-blow"] {
		t.Fatal("priority ignored")
	}
}

func TestRetailBuilds(t *testing.T) {
	binary, dir := os.Getenv("GILDRA_ROTATION_SIMC"), os.Getenv("GILDRA_MID2_DIR")
	for spec, buttons := range builds {
		t.Run(spec, func(t *testing.T) {
			if len(buttons) < 2 || supportedSpecs[spec].Class == "" {
				t.Fatal("unverified catalog")
			}
			keys := []string{}
			for _, b := range buttons {
				if b.Spell <= 0 || !abilityIDPattern.MatchString(b.Key) {
					t.Fatal(b)
				}
				keys = append(keys, b.Key)
			}
			i := furyInput(keys...)
			i.Spec = spec
			i.CombatPolicy.Spec = spec
			if err := ValidateInput(i); err != nil {
				t.Fatal(err)
			}
			if binary == "" || dir == "" {
				t.Skip("set GILDRA_ROTATION_SIMC and GILDRA_MID2_DIR")
			}
			e := SimCEngine{binary: binary, auctionBinary: binary, profileDir: dir, iterations: 30, timeout: 25 * time.Second}
			i.Armory = nil
			i.TalentLoadout = ""
			i.Precision = ""
			i.FightLengthSeconds = 60
			seen := map[string]bool{}
			for _, mode := range []string{"set", "priority"} {
				i.CombatPolicy.Mode = mode
				i.CombatPolicy.Trinkets = mode == "set"
				i.CombatPolicy.Consumables = mode == "set"
				if mode == "priority" {
					slices.Reverse(i.CombatPolicy.Rules)
				}
				report, err := e.run(context.Background(), i)
				if err != nil {
					t.Fatal(mode, err)
				}
				player := report.Sim.Players[0]
				if player.CollectedData.DPS.Mean <= 0 {
					t.Fatal("empty run", mode)
				}
				for _, s := range player.Stats {
					if s.NumExecutes.Mean > 0 {
						seen[strings.ReplaceAll(s.Name, "_", "-")] = true
					}
				}
				t.Logf("%s %.2f", mode, player.CollectedData.DPS.Mean)
			}
			for _, key := range keys {
				if !seen[key] {
					t.Errorf("unobserved %s", key)
				}
			}
		})
	}
}

func TestLongGearEncounter(t *testing.T) {
	i := furyInput("bloodthirst", "raging-blow")
	i.FightLengthSeconds = 601
	if ValidateInput(i) == nil {
		t.Fatal("unbounded duration")
	}
	i.FightLengthSeconds = 600
	i.CombatPolicy.Rules[0].Conditions = []CombatCondition{{Kind: "seconds", Op: "gte", Value: json.RawMessage("550")}}
	if err := ValidateInput(i); err != nil {
		t.Fatal(err)
	}
	binary := os.Getenv("GILDRA_ROTATION_SIMC")
	if binary == "" {
		t.Skip("requires SimC")
	}
	e := SimCEngine{binary: binary, auctionBinary: binary, profileDir: "profiles", iterations: 100, timeout: 30 * time.Second}
	i.Armory = nil
	i.TalentLoadout = ""
	i.Precision = ""
	report, err := e.run(context.Background(), i)
	if err != nil {
		t.Fatal(err)
	}
	for _, s := range report.Sim.Players[0].Stats {
		if s.Name == "bloodthirst" && s.NumExecutes.Mean > 0 && s.NumExecutes.Mean < 35 {
			t.Log(s.NumExecutes.Mean)
			return
		}
	}
	t.Fatal("missing or early Bloodthirst")
}

func TestMaxGearScenarios(t *testing.T) {
	binary, dir := os.Getenv("GILDRA_ROTATION_SIMC"), os.Getenv("GILDRA_MID2_DIR")
	if binary == "" || dir == "" {
		t.Skip("requires real SimC and control profiles")
	}
	actions := map[string][]string{"fury-warrior": {"bloodthirst", "raging-blow", "rampage", "whirlwind", "recklessness", "avatar", "execute"}}
	for spec, buttons := range builds {
		for _, button := range buttons {
			actions[spec] = append(actions[spec], button.Key)
		}
	}
	for spec, buttons := range actions {
		t.Run(spec, func(t *testing.T) {
			input := furyInput(buttons...)
			input.Spec, input.CombatPolicy.Spec = spec, spec
			input.Scenario, input.Targets, input.FightLengthSeconds = "aoe", 8, 600
			input.CombatPolicy.Mode = "set"
			input.CombatPolicy.Trinkets = true
			if err := ValidateInput(input); err != nil {
				t.Fatal(err)
			}
			input.Armory, input.TalentLoadout, input.Precision = nil, "", ""
			engine := SimCEngine{binary: binary, auctionBinary: binary, profileDir: dir, iterations: 30, timeout: 45 * time.Second}
			if spec == "fury-warrior" {
				engine.profileDir = "profiles"
				engine.iterations = 750
			}
			start := time.Now()
			report, err := engine.run(context.Background(), input)
			if err != nil {
				t.Fatal(err)
			}
			dps := report.Sim.Players[0].CollectedData.DPS.Mean
			if !(dps > 0) {
				t.Fatal("empty run")
			}
			t.Logf("max-encounter %s %d %.3f %.3f", spec, engine.iterations, dps, time.Since(start).Seconds())
		})
	}
}

// Same MID2 actor and gear. The second export was produced by SimC with
// spec_talents+=/reckless_abandon:0. Never infer availability from zero casts.
func TestFuryReplacementButtons(t *testing.T) {
	binary := os.Getenv("GILDRA_ROTATION_SIMC")
	if binary == "" {
		t.Skip("set GILDRA_ROTATION_SIMC for native MID2 checks")
	}
	e := SimCEngine{binary: binary, auctionBinary: binary, profileDir: "profiles", iterations: 100, timeout: 30 * time.Second}
	for _, tc := range []struct {
		name, loadout string
		blood, crush  bool
	}{
		{"talent", "", true, true},
		{"without", "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgGDzMmZ2MzMzMDjZmxYmZmlZmxMzMbGzMAAQMW2GYBMBzwEYG2AmZYsBAAzMMGDjBjB", false, false},
		{"condition", "", false, true},
		{"removed", "", true, false},
		{"set", "", true, true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			i := furyInput("recklessness", "bloodthirst", "raging-blow")
			i.Armory = nil
			i.TalentLoadout = tc.loadout
			i.Precision = ""
			switch tc.name {
			case "condition":
				i.CombatPolicy.Rules[1].Conditions = []CombatCondition{{Kind: "targets", Op: "gte", Value: json.RawMessage("2")}}
			case "removed":
				i.CombatPolicy.Rules = i.CombatPolicy.Rules[:2]
			case "set":
				i.CombatPolicy.Mode = "set"
			}
			result, err := e.run(context.Background(), i)
			if err != nil {
				t.Fatal(err)
			}
			p := result.Sim.Players[0]
			counts := map[string]float64{}
			for _, s := range p.Stats {
				counts[s.Name] = s.NumExecutes.Mean
			}
			t.Logf("%.2f DPS bloodthirst %.2f bloodbath %.2f raging_blow %.2f crushing_blow %.2f", p.CollectedData.DPS.Mean, counts["bloodthirst"], counts["bloodbath"], counts["raging_blow"], counts["crushing_blow"])
			if counts["recklessness"] == 0 || (counts["bloodbath"] > 0) != tc.blood || (counts["crushing_blow"] > 0) != tc.crush || (counts["bloodthirst"] > 0) != (tc.name != "condition") || (counts["raging_blow"] > 0) != (tc.name != "removed") {
				t.Fatal("unexpected replacement or base action")
			}
		})
	}
}

// SimC overrides one choice node in the MID2 profile. Sending the same
// policy directly to the worker tests engine readiness independently of web.
func TestFuryAvatarTalent(t *testing.T) {
	const withAvatar = "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgGDzMmZ2MzMzMDjZmZGzMzsMzMmZmZxYmBAAixy2ALgJYGmAzwGwMDjNAAYmhxYYMYM"
	binary := os.Getenv("GILDRA_ROTATION_SIMC")
	if binary == "" {
		t.Skip("set GILDRA_ROTATION_SIMC for native MID2 checks")
	}
	e := SimCEngine{binary: binary, auctionBinary: binary, profileDir: "profiles", iterations: 100, timeout: 30 * time.Second}
	for _, tc := range []struct {
		name, loadout     string
		learned, selected bool
	}{
		{"unlearned", "", false, true},
		{"learned", withAvatar, true, true},
		{"disabled", withAvatar, true, false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			i := furyInput("avatar", "bloodthirst")
			if !tc.selected {
				i.CombatPolicy.Rules = i.CombatPolicy.Rules[1:]
			}
			i.Armory = nil
			i.TalentLoadout = tc.loadout
			i.Precision = ""
			result, err := e.run(context.Background(), i)
			if err != nil {
				t.Fatal(err)
			}
			p := result.Sim.Players[0]
			counts := map[string]float64{}
			for _, s := range p.Stats {
				counts[s.Name] = s.NumExecutes.Mean
			}
			t.Logf("%.2f DPS avatar %.2f bloodthirst %.2f", p.CollectedData.DPS.Mean, counts["avatar"], counts["bloodthirst"])
			if counts["bloodthirst"] == 0 || (counts["avatar"] > 0) != (tc.learned && tc.selected) {
				t.Fatal("Avatar execution mismatch")
			}
		})
	}
}
