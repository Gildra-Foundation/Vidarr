// The pinned spell row carries a factor of four but lacks the family tag.
// Only direct landed damage can trigger the eye (WoWSims EV-0226).
package forever

import (
	"github.com/wowsims/forever/sim/core"
	"github.com/wowsims/forever/sim/core/proto"
	"github.com/wowsims/forever/sim/core/spelldata"
)

func init() {
	triggerRow := spelldata.MustFind(1292674)
	hit := spelldata.MustFind(1292675)
	damage := hit.DamageEffect()
	factor := triggerRow.EffectN(1).BaseValue()
	if factor != 4 || damage.BaseValue() != 2 || triggerRow.ProcFlags[0] != 0x11154 || triggerRow.ProcChance != 100 {
		panic("changed Cursed Murloc Eye")
	}
	core.NewItemEffect(273840, func(agent core.Agent) {
		character := agent.GetCharacter()
		id := core.ActionID{ItemID: 273840}
		cfg := procSpellConfig(character, hit)
		cfg.VersusBonus = character.RegisterVersus(id, proto.VersusEffectKind_VersusEffectKindDamage,
			core.VersusBonus{VersusTargets: core.VersusTargets{Families: []proto.CreatureFamily{proto.CreatureFamily_CreatureFamilyMurloc}}, Multiplier: factor})
		cfg.ApplyEffects = func(sim *core.Simulation, target *core.Unit, spell *core.Spell) {
			spell.CalcAndDealDamage(sim, target, damage.DirectAmount(sim), spell.OutcomeMagicHitAndCrit)
		}
		shadow := character.RegisterSpell(cfg)
		trigger := spelldata.ProcTrigger(character, triggerRow, func(sim *core.Simulation, _ *core.Spell, result *core.SpellResult) {
			if character.IsOpponent(result.Target) {
				shadow.Cast(sim, result.Target)
			}
		})
		trigger.Name, trigger.ActionID, trigger.TriggerImmediately = "Cursed Murloc Eye", id, true
		character.ItemSwap.RegisterProc(273840, character.MakeProcTriggerAura(trigger))
	})
}
