// Optional single-target probe for WoWSims EV-0239. The pinned engine predates
// area-channel cast landing events. Do not use this for multi-target estimates.
package forever

import (
	"time"

	"github.com/wowsims/forever/sim/common/shared"
	"github.com/wowsims/forever/sim/core"
	"github.com/wowsims/forever/sim/core/spelldata"
)

func init() {
	row := spelldata.MustFind(1302190)
	if row.RPPM != 2 || spelldata.MustFind(1302191).EffectN(1).BaseValue() != 48 {
		panic("unexpected Demonic Energy data")
	}
	judgements := make(map[int32]bool)
	for _, spell := range spelldata.ByName("Judgement of Fury") {
		judgements[spell.ID] = true
	}
	shared.NewSpellDataEnergizeProc(shared.SpellDataProc{TriggerSpellID: row.ID,
		Rate: func(c *core.Character, trigger *core.ProcTrigger) {
			times := make(map[*core.SpellResult]time.Duration)
			core.MakePermanent(c.RegisterAura(core.Aura{
				Label: "Demonic Energy Cast Times",
				OnReset: func(_ *core.Aura, _ *core.Simulation) { clear(times) },
				OnCastResult: func(_ *core.Aura, _ *core.Simulation, s *core.Spell, r *core.SpellResult) {
					times[r] = s.CurCast.CastTime
				},
			}))
			trigger.Callback = core.CallbackOnSpellHitDealt
			trigger.Outcome = core.OutcomeLanded
			trigger.RequireDamageDealt = false
			flags := trigger.ProcSpellClassFlags
			trigger.ExtraCondition = nil
			harmfulSpells(c, trigger)
			harmful := trigger.ExtraCondition
			trigger.ExtraCondition = func(sim *core.Simulation, s *core.Spell, r *core.SpellResult) bool {
				duration, ok := times[r]
				delete(times, r)
				if !ok {
					duration = s.CurCast.CastTime
				}
				if !harmful(sim, s, r) && !(judgements[s.ActionID.SpellID] && c.IsOpponent(r.Target)) {
					return false
				}
				return shared.RollCastTimePPM(sim, c, row, flags, duration)
			}
			spelldata.Chance(1)(c, trigger)
		},
	}, []shared.ItemVariant{{ItemID: 18321, ItemName: "Energetic Rod"}})
}
