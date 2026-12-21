package rotationlab

import (
	"encoding/json"
	"errors"
	"strconv"
	"strings"
)

// Separate transport mode so older workers cannot silently run a default APL.
const ActionListModePolicy ActionListMode = "gear-policy"

func (input SimulationInput) gearMode() bool {
	return input.ActionListMode == ActionListModeNative || input.ActionListMode == ActionListModePolicy
}

type CombatPolicy struct {
	Version     int          `json:"version"`
	Edition     string       `json:"edition"`
	Spec        string       `json:"spec"`
	Mode        string       `json:"mode"`
	Rules       []CombatRule `json:"rules"`
	Trinkets    bool         `json:"trinkets"`
	Consumables bool         `json:"consumables"`
	Buffs       []string     `json:"buffs"`
}

type CombatRule struct {
	Ability    string            `json:"ability"`
	Conditions []CombatCondition `json:"conditions"`
}

type CombatCondition struct {
	Kind   string          `json:"kind"`
	Op     string          `json:"op,omitempty"`
	Value  json.RawMessage `json:"value,omitempty"`
	Aura   string          `json:"aura,omitempty"`
	Active *bool           `json:"active,omitempty"`
}

var errCombatPolicy = errors.New("invalid or incompatible combat policy")

func (c CombatCondition) expression() (string, error) {
	if c.Kind == "buff" {
		if c.Active == nil || c.Op != "" || len(c.Value) > 0 || (c.Aura != "enrage" && c.Aura != "recklessness" && c.Aura != "avatar") {
			return "", errCombatPolicy
		}
		state := "down"
		if *c.Active {
			state = "up"
		}
		return "buff." + c.Aura + "." + state, nil
	}
	if c.Active != nil || c.Aura != "" {
		return "", errCombatPolicy
	}
	field, lo, hi := "", 0, 100
	switch c.Kind {
	case "rage":
		field = "rage"
	case "targets":
		field, lo, hi = "active_enemies", 1, 8
	case "seconds":
		field, hi = "time", 300
	case "remaining":
		field, hi = "fight_remains", 300
	case "health":
		field = "target.health.pct"
	default:
		return "", errCombatPolicy
	}
	op, ok := map[string]string{"gte": ">=", "lte": "<="}[c.Op]
	n, err := strconv.Atoi(string(c.Value))
	if !ok || err != nil || n < lo || n > hi {
		return "", errCombatPolicy
	}
	return field + op + strconv.Itoa(n), nil
}

func (p *CombatPolicy) compile() ([]string, error) {
	if p == nil || p.Version != 1 || p.Edition != "retail" || p.Spec != "fury-warrior" ||
		(p.Mode != "priority" && p.Mode != "set") || len(p.Rules) < 1 || len(p.Rules) > 7 ||
		len(p.Buffs) > 1 || (len(p.Buffs) == 1 && p.Buffs[0] != "raid") {
		return nil, errCombatPolicy
	}
	selected := map[string][]string{}
	for _, r := range p.Rules {
		switch r.Ability {
		case "recklessness", "avatar", "bloodthirst", "raging-blow", "rampage", "whirlwind", "execute":
		default:
			return nil, errCombatPolicy
		}
		if _, ok := selected[r.Ability]; ok || len(r.Conditions) > 8 {
			return nil, errCombatPolicy
		}
		selected[r.Ability] = nil
		for _, c := range r.Conditions {
			condition, err := c.expression()
			if err != nil {
				return nil, err
			}
			selected[r.Ability] = append(selected[r.Ability], condition)
		}
	}
	args := []string{"default_actions=0", "optimal_raid=" + strconv.Itoa(len(p.Buffs)),
		"actions.precombat=snapshot_stats", "actions.precombat+=/berserker_stance,toggle=on", "actions=auto_attack"}
	if p.Trinkets {
		args = append(args, "actions+=/use_item,slot=trinket1", "actions+=/use_item,slot=trinket2")
	}
	if p.Consumables {
		args = append(args, "potion=lights_potential_2", "actions+=/potion,if=buff.recklessness.up|fight_remains<25")
	} else {
		args = append(args, "potion=disabled", "flask=disabled", "food=disabled", "augmentation=disabled")
	}
	add := func(key string, extra ...string) {
		conditions, ok := selected[key]
		if !ok {
			return
		}
		action := "actions+=/" + strings.ReplaceAll(key, "-", "_")
		if conditions = append(extra, conditions...); len(conditions) > 0 {
			action += ",if=" + strings.Join(conditions, "&")
		}
		args = append(args, action)
	}
	if p.Mode == "priority" {
		for _, r := range p.Rules {
			add(r.Ability)
		}
	} else {
		// Common decisions in the MID2 Slayer and Thane lists, restricted to
		// selected buttons. No run_action_list can resurrect unselected actions.
		add("recklessness")
		add("avatar")
		add("rampage", "(buff.enrage.remains<gcd|rage>=100)")
		add("whirlwind", "active_enemies>1", "talent.improved_whirlwind", "buff.whirlwind.stack=0")
		add("rampage")
		add("execute")
		add("raging-blow", "talent.slayers_dominance")
		add("bloodthirst")
		add("raging-blow")
		add("whirlwind")
	}
	return args, nil
}
