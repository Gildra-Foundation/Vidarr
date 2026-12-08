package rotationlab

import (
	"encoding/json"
	"errors"
)

type tankItem struct {
	ID       int  `json:"id"`
	Level    int  `json:"ilevel"`
	Unknown  *int `json:"unknown_bonus_count"`
	Tuning   bool `json:"content_tuning_known"`
	Redirect bool `json:"redirected_stats_known"`
}

// Require the simulator to load the whole snapshot. A successful process
// alone does not establish that the expected item was worn in every slot.
func confirmTankEquipment(input SimulationInput, gear map[string]tankItem) error {
	invalid := errors.New("unverified tank equipment")
	var snapshot struct {
		Items []struct {
			Item  armoryID   `json:"item"`
			Slot  armoryType `json:"slot"`
			Level struct {
				Value int `json:"value"`
			} `json:"level"`
		} `json:"equipped_items"`
	}
	if input.Armory == nil || json.Unmarshal(input.Armory.Equipment, &snapshot) != nil {
		return invalid
	}
	type expectedItem struct{ id, level int }
	expected := make(map[string]expectedItem)
	for _, item := range snapshot.Items {
		slot := variantReportSlot(ownedSimCSlot(item.Slot.Type))
		if slot == "shirt" || slot == "tabard" {
			continue
		}
		if slot == "" || item.Item.ID <= 0 || item.Level.Value <= 0 || expected[slot].id != 0 {
			return invalid
		}
		expected[slot] = expectedItem{item.Item.ID, item.Level.Value}
	}
	changes := input.GearChanges
	if input.GearChange != nil {
		changes = []GearChange{*input.GearChange}
	}
	for _, change := range changes {
		expected[variantReportSlot(change.Slot)] = expectedItem{change.ItemID, 0}
	}
	if len(expected) == 0 {
		return invalid
	}
	for slot, item := range gear {
		if slot == "shirt" || slot == "tabard" {
			continue
		}
		want, ok := expected[slot]
		if !ok || item.ID != want.id || item.Level <= 0 || (want.level != 0 && item.Level != want.level) ||
			item.Unknown == nil || *item.Unknown != 0 || !item.Tuning || !item.Redirect {
			return invalid
		}
		delete(expected, slot)
	}
	if len(expected) != 0 {
		return invalid
	}
	return nil
}
