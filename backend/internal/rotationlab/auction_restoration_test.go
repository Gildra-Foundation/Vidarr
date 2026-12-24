package rotationlab

import "testing"

func TestRestorationDamageBoundary(t *testing.T) {
	in := nativeGearInput(t)
	in.Spec = "restoration-druid"
	in.Precision = auctionCandidatePrecision
	if !restorationDamage(in) {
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
		if restorationDamage(changed) {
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
