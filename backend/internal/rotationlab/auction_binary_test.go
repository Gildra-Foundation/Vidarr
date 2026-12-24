package rotationlab

import (
	"os"
	"testing"
)

func TestAuctionBinaryScope(t *testing.T) {
	e := &SimCEngine{binary: "normal"}
	wanted := SimulationInput{Precision: auctionCandidatePrecision, ActionListMode: ActionListModeNative, marketCombat: true}
	assert := func(i SimulationInput, fast bool) {
		t.Helper()
		path, args := e.combatCommand(i, []string{"existing"})
		if fast && (path != e.auctionBinary || len(args) != 3 || args[1] != "buff_uptime_timeline=0" || args[2] != "buff_stack_uptime_timeline=0") ||
			!fast && (path != "normal" || len(args) != 1) || args[0] != "existing" {
			t.Fatal(path, args)
		}
	}
	assert(wanted, false)
	if e.ConfigureAuctionBinary(t.TempDir()) == nil {
		t.Fatal("directory accepted")
	}
	path, err := os.Executable()
	if err != nil || e.ConfigureAuctionBinary(path) != nil {
		t.Fatal(err)
	}
	for _, precision := range []string{auctionQuickProbePrecision, auctionCandidatePrecision, auctionFinalistPrecision, auctionConfirmPrecision} {
		x := wanted
		x.Precision = precision
		assert(x, true)
		x.marketCombat = false
		assert(x, false)
	}
	for _, change := range []func(*SimulationInput){
		func(x *SimulationInput) { x.tankProfile = "raid" },
		func(x *SimulationInput) { x.withoutSeasonSet = true },
		func(x *SimulationInput) { x.ActionListMode = ActionListModeCustom },
		func(x *SimulationInput) { x.Precision = "finalist" },
	} {
		x := wanted
		change(&x)
		assert(x, false)
	}
}
