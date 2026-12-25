package rotationlab

import "encoding/json"

// NativeItemEffects is evidence from one exact variant, not a certificate
// that the registered driver handles every mechanic or even deals damage.
type NativeItemEffects struct {
	Spells   []ItemSpellRecord   `json:"spells"`
	Handlers []ItemEffectHandler `json:"handlers"`
}

type ItemSpellRecord struct {
	SpellID         int `json:"spellId"`
	Trigger         int `json:"trigger"`
	Group           int `json:"group"`
	CooldownMS      int `json:"cooldownMs"`
	GroupCooldownMS int `json:"groupCooldownMs"`
}

type ItemEffectHandler struct {
	SpellID        int `json:"spellId"`
	TriggerSpellID int `json:"triggerSpellId"`
	Kind           int `json:"kind"`
	Source         int `json:"source"`
}

func effectFields(data json.RawMessage, width int) ([]int, bool) {
	var fields []*int
	if len(data) > 8192 || json.Unmarshal(data, &fields) != nil || fields == nil || len(fields)%width != 0 || len(fields) > width*64 {
		return nil, false
	}
	out := make([]int, len(fields))
	for i, x := range fields {
		if x == nil || *x < -2147483648 || *x > 2147483647 {
			return nil, false
		}
		out[i] = *x
	}
	return out, true
}

func parseItemEffects(revision string, item map[string]json.RawMessage) *NativeItemEffects {
	if !auditedItemRevision(revision) || string(item["gildra_no_item_effects"]) != "false" {
		return nil
	}
	spells, ok := effectFields(item["gildra_item_spells_v1"], 5)
	handlers, valid := effectFields(item["gildra_item_handlers_v1"], 4)
	if !ok || !valid || len(spells)+len(handlers) == 0 {
		return nil
	}
	result := &NativeItemEffects{Spells: make([]ItemSpellRecord, 0, len(spells)/5), Handlers: make([]ItemEffectHandler, 0, len(handlers)/4)}
	for len(spells) > 0 {
		if spells[0] <= 0 || spells[1] < 0 || spells[1] > 6 || spells[1] == 3 || spells[2] < -1 || spells[3] < -1 || spells[4] < -1 {
			return nil
		}
		result.Spells = append(result.Spells, ItemSpellRecord{spells[0], spells[1], spells[2], spells[3], spells[4]})
		spells = spells[5:]
	}
	for len(handlers) > 0 {
		if handlers[0] < 0 || handlers[1] < 0 || handlers[2] < -1 || handlers[2] > 3 || handlers[3] < -1 || handlers[3] > 9 {
			return nil
		}
		result.Handlers = append(result.Handlers, ItemEffectHandler{handlers[0], handlers[1], handlers[2], handlers[3]})
		handlers = handlers[4:]
	}
	return result
}
