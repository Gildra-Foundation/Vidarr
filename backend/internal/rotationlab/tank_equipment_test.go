package rotationlab

import (
	"encoding/json"
	"testing"
)

func TestConfirmTankEquipment(t *testing.T) {
	input := SimulationInput{Armory: &ArmorySnapshot{Equipment: json.RawMessage(`{"equipped_items":[
  {"slot":{"type":"WRIST"},"item":{"id":3},"level":{"value":320}},
  {"slot":{"type":"FINGER_2"},"item":{"id":4},"level":{"value":331}},
  {"slot":{"type":"SHIRT"},"item":{"id":1}}]}`)}}
	zero, one := 0, 1
	wrist := tankItem{3, 320, &zero, true, true}
	ring := tankItem{4, 331, &zero, true, true}
	gear := map[string]tankItem{"wrists": wrist, "finger2": ring}
	if err := confirmTankEquipment(input, gear); err != nil {
		t.Fatal(err)
	}
	for _, bad := range []tankItem{{3, 321, &zero, true, true}, {9, 320, &zero, true, true}, {3, 320, nil, true, true},
		{3, 320, &one, true, true}, {3, 320, &zero, false, true}, {3, 320, &zero, true, false}} {
		gear["wrists"] = bad
		if confirmTankEquipment(input, gear) == nil {
			t.Fatal(bad)
		}
	}
	delete(gear, "wrists")
	if confirmTankEquipment(input, gear) == nil {
		t.Fatal("missing slot")
	}
	gear["wrists"] = wrist
	gear["finger1"] = ring
	if confirmTankEquipment(input, gear) == nil {
		t.Fatal("extra slot")
	}
	delete(gear, "finger1")
	input.GearChanges = []GearChange{{Slot: "finger2", ItemID: 5}}
	if confirmTankEquipment(input, gear) == nil {
		t.Fatal("replacement not equipped")
	}
	gear["finger2"] = tankItem{5, 334, &zero, true, true}
	if err := confirmTankEquipment(input, gear); err != nil {
		t.Fatal(err)
	}
}
