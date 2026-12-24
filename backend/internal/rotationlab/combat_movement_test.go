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

func TestGearTimingAdmission(t *testing.T) {
	i := furyInput("bloodthirst")
	p := i.CombatPolicy
	args, err := p.compile()
	if err != nil || strings.Contains(strings.Join(args, " "), "queue_lag") {
		t.Fatal("must keep native queue timing by default")
	}
	for _, ms := range []int{-1, 0, 49, 50, 150, 300, 301, 10000} {
		p.QueueLagMs = &ms
		if (ValidateInput(i) == nil) != (ms == 50 || ms == 150 || ms == 300) {
			t.Fatal(ms)
		}
	}
	ms := 150
	p.QueueLagMs = &ms
	i.Spec = "frost-mage"
	p.Spec = i.Spec
	p.Rules[0].Ability = "frostbolt"
	if ValidateInput(i) == nil {
		t.Fatal("unverified queue timing")
	}
}

func timingControls(t *testing.T, run func(*SimCEngine, SimulationInput)) {
	t.Helper()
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
		run(&e, i)
	}
}

// Both the detailed simulation and the auction evaluator must see the
// identical scenario. The representative trace contains one iteration,
// while the means are over the entire 100-fight sample.
func measureTiming(t *testing.T, e *SimCEngine, i SimulationInput) (dps, count float64, times []float64) {
	t.Helper()
	report, err := e.run(context.Background(), i)
	if err != nil {
		t.Fatal(err)
	}
	player := report.Sim.Players[0]
	data := player.CollectedData
	active := func(name string) bool {
		return name == "bloodthirst" || name == "raging_blow" || name == "whirlwind" || name == "fireball"
	}
	for _, a := range data.ActionSequence {
		if active(a.Name) {
			times = append(times, a.Time)
		}
	}
	for _, s := range player.Stats {
		if active(s.Name) {
			count += s.NumExecutes.Mean
		}
	}
	if len(times) < 2 {
		t.Fatal("missing actions")
	}
	thin := i
	thin.Precision = auctionCandidatePrecision
	payload, err := e.runReport(context.Background(), thin, nil)
	if err != nil {
		t.Fatal(err)
	}
	measurements, err := parseSimulationBatch(thin, payload, 1, 100)
	if err != nil || measurements[0].DPSMean != data.DPS.Mean {
		t.Fatalf("auction measurement mismatch %s %v", i.Spec, err)
	}
	return data.DPS.Mean, count, times
}

func TestGearMovementSimC(t *testing.T) {
	timingControls(t, func(e *SimCEngine, i SimulationInput) {
		var baseline, previousCount float64
		for _, d := range []int{0, 14, 28, 42} {
			if d != 0 {
				i.CombatPolicy.MovementYards = &d
			}
			dps, count, times := measureTiming(t, e, i)
			var last, next float64
			// Some melee swings still land while crossing the first few yards.
			for _, at := range times {
				if at < 11 {
					last = at
				} else {
					next = at
					break
				}
			}
			t.Logf("%s %d yd %.3f DPS %.2f casts before=%.3f after=%.3f", i.Spec, d, dps, count, last, next)
			if d == 0 {
				baseline = dps
			} else if dps >= baseline || last <= 0 || next < 10+float64(d)/7 || next >= 30 || count <= 0 || count >= previousCount {
				t.Errorf("missing movement or return %s %d", i.Spec, d)
			}
			previousCount = count
		}
	})
}

func TestGearTimingSimC(t *testing.T) {
	timingControls(t, func(e *SimCEngine, i SimulationInput) {
		var previousGap, previousCount, baseline float64
		for _, ms := range []int{0, 50, 150, 300} {
			if ms != 0 {
				i.CombatPolicy.QueueLagMs = &ms
			}
			dps, count, times := measureTiming(t, e, i)
			gap := times[1] - times[0]
			if ms == 0 {
				t.Logf("%s default %.3f DPS %.2f casts gap %.3f", i.Spec, dps, count, gap)
			} else {
				t.Logf("%s %d ms %.3f DPS %.2f casts gap %.3f", i.Spec, ms, dps, count, gap)
			}
			if ms == 0 {
				baseline = dps
			} else if gap <= previousGap || count >= previousCount || dps >= baseline {
				t.Errorf("queue timing %s %d", i.Spec, ms)
			}
			previousGap, previousCount = gap, count
		}
		yards := 28
		i.CombatPolicy.MovementYards = &yards
		// The representative iteration can differ when a raid event changes
		// the result distribution. Compare the combined run to both controls.
		dps, count, times := measureTiming(t, e, i)
		i.CombatPolicy.QueueLagMs = nil
		movingDPS, movingCount, _ := measureTiming(t, e, i)
		next := 0.0
		for _, at := range times {
			if at >= 11 {
				next = at
				break
			}
		}
		t.Logf("%s 28 yd + 300 ms %.3f DPS %.2f casts gap %.3f resume %.3f", i.Spec, dps, count, times[1]-times[0], next)
		if count >= previousCount || count >= movingCount || dps >= movingDPS || next < 14 || next >= 30 {
			t.Errorf("movement with queue delay %s", i.Spec)
		}
	})
}

// A profileset runs on a separate SimC instance. An option inherited only
// by the primary actor would bias the ranking despite correct single runs.
func TestGearTimingBatchSimC(t *testing.T) {
	timingControls(t, func(e *SimCEngine, i SimulationInput) {
		i.Precision = auctionCandidatePrecision
		ms, yards := 150, 28
		i.CombatPolicy.QueueLagMs = &ms
		i.CombatPolicy.MovementYards = &yards
		verifyTimingBatch(t, e, i)
	})
}

func verifyTimingBatch(t *testing.T, e *SimCEngine, i SimulationInput) {
	t.Helper()
	neck := GearChange{Slot: "neck", ItemID: 268265, BonusIDs: []int{13335, 13848, 13987}}
	rows, err := e.runPreparedBatch(context.Background(), simulationBatch{
		Base: i, Candidates: []batchCandidate{{}, {GearChanges: []GearChange{neck}}},
	}, nil)
	if err != nil {
		t.Fatal(err)
	}
	// MID2 fixture files do not use the Armory-only gear override path.
	// Apply the same serialized line to one standalone actor for comparison.
	direct, err := e.runPreparedBatch(context.Background(), simulationBatch{
		Base: i, Candidates: []batchCandidate{{ownedLines: []string{serializeGearChange(neck)}}},
	}, nil)
	if err != nil {
		t.Fatal(err)
	}
	t.Logf("%s equipped %.3f candidate %.3f single %.3f", i.Spec, rows[0].DPSMean, rows[1].DPSMean, direct[0].DPSMean)
	if rows[0].DPSMean == rows[1].DPSMean || rows[1].DPSMean != direct[0].DPSMean {
		t.Errorf("profileset timing or gear mismatch for %s", i.Spec)
	}
}
