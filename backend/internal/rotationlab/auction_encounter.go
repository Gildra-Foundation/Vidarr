package rotationlab

import "strconv"

// SimC labels both continuous damage and scripted events as Patchwerk.
// Check the actual encounter before accepting any measurement in the batch.
type auctionEncounterOptions struct {
	Targets   int      `json:"desired_targets"`
	Duration  float64  `json:"max_time"`
	Fixed     bool     `json:"fixed_time"`
	Variation *float64 `json:"vary_combat_length"`
	Style     string   `json:"fight_style"`
	QueueLag  float64  `json:"queue_lag"`
}

type auctionRaidEvent struct {
	Name     string  `json:"name"`
	Type     string  `json:"type"`
	First    float64 `json:"first"`
	Cooldown float64 `json:"cooldown"`
	Duration float64 `json:"duration"`
}

func (o auctionEncounterOptions) matches(input SimulationInput, events []auctionRaidEvent) bool {
	if o.Targets != input.Targets || o.Targets < 1 || o.Duration != float64(input.FightLengthSeconds) ||
		o.Duration <= 0 || !o.Fixed || o.Variation == nil || *o.Variation != 0 || o.Style != "Patchwerk" {
		return false
	}
	// A standard tank heal is injected by SimC's enemy module.
	if n := len(events); n > 0 && (supportedSpecs[input.Spec].Role == "tank" || input.Spec == "augmentation-evoker") {
		last := events[n-1]
		if last.Name == "tank_heal" && last.Type == "heal" && last.Cooldown == 5 && last.Duration == 0 {
			events = events[:n-1]
		}
	}
	p := input.CombatPolicy
	if p == nil {
		return len(events) == 0
	}
	if p.QueueLagMs != nil && o.QueueLag != float64(*p.QueueLagMs)/1000 {
		return false
	}
	if p.MovementYards == nil && p.InvulnerableSeconds == nil {
		return len(events) == 0
	}
	if len(events) != 1 || events[0].First != 10 || events[0].Cooldown != 900 {
		return false
	}
	event := events[0]
	if p.MovementYards != nil {
		// JSON2 omits movement distance. Tag the generated event with it.
		return p.InvulnerableSeconds == nil && event.Type == "movement_distance" && event.Name == "away_"+strconv.Itoa(*p.MovementYards)
	}
	return event.Type == "invulnerable" && event.Duration == float64(*p.InvulnerableSeconds)
}
