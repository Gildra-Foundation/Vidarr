package rotationlab

import (
	"encoding/json"
	"testing"
)

func TestVariantEffectRecordsKeepOrderAndUnregisteredSpells(t *testing.T) {
	variant := enhancementReport(t, func(item map[string]any) {
		item["gildra_no_item_effects"] = false
		item["gildra_item_spells_v1"] = []int{101, 0, 9, 120000, 20000, 102, 1, 0, -1, 0, 102, 1, 0, -1, 0}
		item["gildra_item_handlers_v1"] = []int{101, 201, 1, 0}
	})
	proof := variant.NativeItemEffectsV1
	if variant.NativeNoItemEffects || proof == nil || len(proof.Spells) != 3 || len(proof.Handlers) != 1 ||
		proof.Spells[0] != (ItemSpellRecord{101, 0, 9, 120000, 20000}) || proof.Spells[1] != proof.Spells[2] ||
		proof.Handlers[0] != (ItemEffectHandler{101, 201, 1, 0}) {
		t.Fatalf("effect trace changed: %+v", proof)
	}
	ignored := enhancementReport(t, func(item map[string]any) {
		item["gildra_no_item_effects"] = false
		item["gildra_item_spells_v1"] = []int{226221, 5, 0, -1, 0}
		item["gildra_item_handlers_v1"] = []int{}
	})
	if ignored.NativeItemEffectsV1 == nil || ignored.NativeItemEffectsV1.Handlers == nil || ignored.NativeNoItemEffects {
		t.Fatal("unregistered effect was dropped")
	}
}

func TestVariantEffectEvidenceRejectsConflictsAndUnknownLayouts(t *testing.T) {
	for _, bad := range []any{nil, []int{}, []int{1}, []int{123, 3, 0, 0, 0}, []int{123, 0, -2, 0, 0}, []any{123, nil, 1, 2, 3}, []int{0, 1, 0, 0, 0}} {
		r := enhancementReport(t, func(item map[string]any) {
			item["gildra_no_item_effects"] = false
			item["gildra_item_spells_v1"] = bad
			item["gildra_item_handlers_v1"] = []int{}
		})
		if r.NativeItemEffectsV1 != nil || r.NativeNoItemEffects {
			t.Fatalf("invalid proof accepted: %v", bad)
		}
	}
	r := enhancementReport(t, func(item map[string]any) {
		item["gildra_no_item_effects"] = true
		item["gildra_item_handlers_v1"] = []int{1, 2, 1, 0}
	})
	if r.NativeNoItemEffects || r.NativeItemEffectsV1 != nil {
		t.Fatal("contradictory no-effect proof")
	}
	raw := map[string]json.RawMessage{"gildra_no_item_effects": []byte("false"), "gildra_item_spells_v1": []byte("[]"), "gildra_item_handlers_v1": []byte("[1,2,1,0]")}
	if parseItemEffects("18428cd", raw) == nil || parseItemEffects("8845492", raw) != nil {
		t.Fatal("unexpected SimC revision")
	}
}
