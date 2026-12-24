package rotationlab

import (
	"strings"
	"testing"
)

func TestAuctionEncounterRejectsCrossScenarioScores(t *testing.T) {
	input := nativeGearInput(t)
	parse := func(payload string) bool {
		rows, err := parseSimulationBatch(input, []byte(payload), 3, 100)
		if err != nil && rows != nil {
			t.Fatal("partial batch escaped")
		}
		return err == nil
	}
	if !parse(batchReportFixture) {
		t.Fatal("missing valid control")
	}
	for _, pair := range [][2]string{
		{`"desired_targets":1`, `"desired_targets":5`},
		{`"max_time":120`, `"max_time":90`},
		{`"fixed_time":true`, `"fixed_time":false`},
		{`"vary_combat_length":0,`, ""},
		{`"vary_combat_length":0`, `"vary_combat_length":0.2`},
		{"Patchwerk", "DungeonSlice"},
		{`"valid_fight_style":true`, `"valid_fight_style":false`},
		{`"valid_fight_style":true,`, ""},
	} {
		if parse(strings.Replace(batchReportFixture, pair[0], pair[1], 1)) {
			t.Errorf("accepted drift in %s", pair[0])
		}
	}
	event := func(body string) string {
		return strings.Replace(batchReportFixture, `"players":`, `"raid_events":[`+body+`],"players":`, 1)
	}
	movement := event(`{"name":"away_14","type":"movement_distance","first":10,"cooldown":900}`)
	if parse(movement) {
		t.Fatal("unexpected movement accepted")
	}
	input = furyInput("bloodthirst")
	input.FightLengthSeconds = 120
	input.Targets = 1
	distance, lag, downtime := 14, 150, 6
	input.CombatPolicy.MovementYards = &distance
	if !parse(movement) || parse(batchReportFixture) || parse(strings.Replace(movement, "away_14", "away_28", 1)) {
		t.Fatal("movement mismatch")
	}
	input.CombatPolicy.MovementYards = nil
	input.CombatPolicy.InvulnerableSeconds = &downtime
	phase := event(`{"type":"invulnerable","first":10,"cooldown":900,"duration":6}`)
	if !parse(phase) || parse(movement) || parse(strings.Replace(phase, `"duration":6`, `"duration":3`, 1)) {
		t.Fatal("phase mismatch")
	}
	input.CombatPolicy.QueueLagMs = &lag
	if parse(phase) || !parse(strings.Replace(phase, `"options":{`, `"options":{"queue_lag":0.15,`, 1)) {
		t.Fatal("timing mismatch")
	}
}
