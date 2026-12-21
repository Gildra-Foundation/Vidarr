package rotationlab

import (
	"context"
	"os"
	"strings"
	"testing"
	"time"
)

func TestGearMovementAdmission(t *testing.T) {
	i := furyInput("bloodthirst")
	p := i.CombatPolicy
	args, err := p.compile()
	if err != nil || strings.Contains(strings.Join(args, " "), "raid_events") {
		t.Fatal("movement must be opt-in")
	}
	for _, d := range []int{-1, 0, 1, 13, 14, 28, 42, 43, 1000} {
		p.MovementYards = &d
		if (ValidateInput(i) == nil) != (d == 14 || d == 28 || d == 42) {
			t.Fatal(d)
		}
	}
	d := 28
	p.MovementYards = &d
	i.Spec = "frost-mage"
	p.Spec = i.Spec
	p.Rules[0].Ability = "frostbolt"
	if ValidateInput(i) == nil {
		t.Fatal("untested specialization accepted")
	}
}

func TestGearMovementSimC(t *testing.T) {
	binary, dir := os.Getenv("GILDRA_ROTATION_SIMC"), os.Getenv("GILDRA_MID2_DIR")
	if binary == "" || dir == "" {
		t.Skip("requires native SimC and MID2")
	}
	e := SimCEngine{binary: binary, auctionBinary: binary, profileDir: dir, iterations: 100, timeout: 25 * time.Second}
	for _, spec := range []string{"fury-warrior", "fire-mage"} {
		i := furyInput("bloodthirst", "raging-blow", "whirlwind")
		if spec == "fire-mage" {
			i = furyInput("fireball")
		}
		i.Spec = spec
		i.CombatPolicy.Spec = spec
		i.FightLengthSeconds = 30
		if err := ValidateInput(i); err != nil {
			t.Fatal(err)
		}
		i.Armory = nil
		i.TalentLoadout = ""
		i.Precision = ""
		var baseline, previousCount float64
		for _, d := range []int{0, 14, 28, 42} {
			if d != 0 {
				i.CombatPolicy.MovementYards = &d
			}
			report, err := e.run(context.Background(), i)
			if err != nil {
				t.Fatal(err)
			}
			player := report.Sim.Players[0]
			data := player.CollectedData
			var last, next, count float64
			for _, a := range data.ActionSequence {
				if a.Name != "bloodthirst" && a.Name != "raging_blow" && a.Name != "whirlwind" && a.Name != "fireball" {
					continue
				}
				// A melee swing is still possible while crossing the first few yards.
				// Check the interval around the turn, not an instant stun at t=10.
				if a.Time < 11 {
					last = a.Time
				} else if next == 0 {
					next = a.Time
				}
			}
			for _, s := range player.Stats {
				if s.Name == "fireball" || s.Name == "bloodthirst" || s.Name == "raging_blow" || s.Name == "whirlwind" {
					count += s.NumExecutes.Mean
				}
			}
			t.Logf("%s %d yd %.3f DPS %.2f casts before=%.3f after=%.3f", spec, d, data.DPS.Mean, count, last, next)
			if d == 0 {
				baseline = data.DPS.Mean
			} else if data.DPS.Mean >= baseline || last <= 0 || next < 10+float64(d)/7 || next >= 30 || count <= 0 || count >= previousCount {
				t.Errorf("missing movement or return %s %d", spec, d)
			}
			previousCount = count
			thin := i
			thin.Precision = auctionCandidatePrecision
			payload, err := e.runReport(context.Background(), thin, nil)
			if err != nil {
				t.Fatal(err)
			}
			measurements, err := parseSimulationBatch(payload, 1, 100)
			if err != nil || measurements[0].DPSMean != data.DPS.Mean {
				t.Fatalf("auction measurement mismatch %s %d %v", spec, d, err)
			}
		}
	}
}
