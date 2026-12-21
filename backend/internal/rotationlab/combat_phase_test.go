package rotationlab

import "testing"

func TestGearPhaseAdmission(t *testing.T) {
	i := furyInput("bloodthirst")
	p := i.CombatPolicy
	for _, s := range []int{-1, 0, 1, 3, 6, 9, 10, 11, 101} {
		p.InvulnerableSeconds = &s
		if (ValidateInput(i) == nil) != (s == 3 || s == 6 || s == 10) {
			t.Fatal(s)
		}
	}
	s, d := 6, 14
	p.InvulnerableSeconds = &s
	p.MovementYards = &d
	if ValidateInput(i) == nil {
		t.Fatal("overlapping events accepted")
	}
	p.MovementYards = nil
	i.Spec = "frost-mage"
	p.Spec = i.Spec
	p.Rules[0].Ability = "frostbolt"
	if ValidateInput(i) == nil {
		t.Fatal("unverified phase")
	}
}

func TestGearPhaseSimC(t *testing.T) {
	timingControls(t, func(e *SimCEngine, i SimulationInput) {
		for _, n := range []int{1, 8} {
			i.Targets = n
			if n == 8 {
				i.Scenario = "aoe"
			}
			var previous float64
			for _, s := range []int{0, 3, 6, 10} {
				i.CombatPolicy.InvulnerableSeconds = nil
				if s != 0 {
					i.CombatPolicy.InvulnerableSeconds = &s
				}
				dps, count, times := measureTiming(t, e, i)
				var before, after float64
				for _, at := range times {
					if at < 10 {
						before = at
					} else {
						after = at
						break
					}
				}
				t.Logf("%s targets %d phase %d DPS %.3f casts %.2f before %.3f after %.3f", i.Spec, n, s, dps, count, before, after)
				if s != 0 && (count >= previous || before <= 0 || after < float64(10+s) || after >= 30) {
					t.Errorf("phase did not suspend and resume attacks: %s %d targets %ds", i.Spec, n, s)
				}
				previous = count
			}
		}
	})
}

func TestGearPhaseBatchSimC(t *testing.T) {
	timingControls(t, func(e *SimCEngine, i SimulationInput) {
		i.Precision = auctionCandidatePrecision
		i.Scenario, i.Targets = "aoe", 8
		ms, seconds := 150, 6
		i.CombatPolicy.QueueLagMs = &ms
		i.CombatPolicy.InvulnerableSeconds = &seconds
		verifyTimingBatch(t, e, i)
	})
}
