package rotationlab

import (
	"slices"
	"strings"
	"testing"
)

func TestRestorationDamageBoundary(t *testing.T) {
	in := nativeGearInput(t)
	in.Spec = "restoration-druid"
	in.Precision = auctionCandidatePrecision
	if !healerAuctionDamage(in) {
		t.Fatal("native personal damage unavailable")
	}
	for _, change := range []func(*SimulationInput){
		func(i *SimulationInput) { i.Armory = nil },
		func(i *SimulationInput) { i.Precision = "" },
		func(i *SimulationInput) { i.Spec = "holy-paladin" },
		func(i *SimulationInput) { i.ActionListMode = "custom" },
		func(i *SimulationInput) { i.CombatPolicy = &CombatPolicy{} },
		func(i *SimulationInput) { i.tankProfile = "raid" },
	} {
		changed := in
		change(&changed)
		if healerAuctionDamage(changed) {
			t.Fatal("unsupported healing input admitted")
		}
	}
	main := simcActorIdentity{Role: "spell", Specialization: "Restoration Druid", Level: 90, Talents: &in.TalentLoadout}
	actor := func(int) simcActorIdentity { return main }
	if !validAuctionActors(in.Spec, 1, actor) || validAuctionActors("restoration-shaman", 1, actor) || validAuctionActors(in.Spec, 2, actor) {
		t.Fatal("wrong restoration actor")
	}
	main.Role = "heal"
	if validAuctionActors(in.Spec, 1, actor) {
		t.Fatal("healing role accepted")
	}
}

func TestLimitedDamageModels(t *testing.T) {
	for _, tc := range []struct {
		spec, actor            string
		experimental, blizzard bool
	}{
		{"discipline-priest", "Discipline Priest", true, false},
		{"holy-priest", "Holy Priest", true, true},
		{"preservation-evoker", "Preservation Evoker", false, true},
	} {
		t.Run(tc.spec, func(t *testing.T) {
			in := nativeGearInput(t)
			in.Spec = tc.spec
			in.Precision = auctionCandidatePrecision
			engine := SimCEngine{iterations: 100}
			args := engine.arguments(in, "report", "profile")
			if !slices.Contains(args, "role=spell") || slices.Contains(args, "allow_experimental_specializations=1") != tc.experimental || slices.Contains(args, "use_blizzard_action_list=1") != tc.blizzard {
				t.Fatal(args)
			}
			raw := strings.Replace(batchReportFixture, `"valid_fight_style"`, `"specialization":"`+tc.actor+`","role":"spell","level":90,"talents":"starter","valid_fight_style"`, 1)
			rows, err := parseSimulationBatch(in, []byte(raw), 3, 100)
			if err != nil {
				t.Fatal(err)
			}
			for _, r := range rows {
				result := measurementResult(in, r, nil, nil)
				if !r.ModelWarning || !result.ModelWarning || strings.Contains(result.ModelNotice, "experimental") != tc.experimental || (result.Accuracy.RotationSource == "simulationcraft-blizzard-apl") != tc.blizzard {
					t.Fatal(result.ModelNotice)
				}
			}
			for _, bad := range []string{
				strings.Replace(raw, "18428cd3902", "18428cdfake", 1),
				strings.Replace(raw, tc.actor, "Shadow Priest", 1),
				strings.Replace(raw, `"spell"`, `"heal"`, 1),
			} {
				if _, err := parseSimulationBatch(in, []byte(bad), 3, 100); err == nil {
					t.Fatal("unverified model")
				}
			}
			in.Precision = ""
			args = engine.arguments(in, "report", "profile")
			if healerAuctionDamage(in) || slices.Contains(args, "allow_experimental_specializations=1") || slices.Contains(args, "use_blizzard_action_list=1") {
				t.Fatal("non-auction request changed")
			}
		})
	}
}
