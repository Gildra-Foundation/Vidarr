package rotationlab

import (
	_ "embed"
	"encoding/json"
	"errors"
	"slices"
	"strconv"
	"strings"
)

// Only this embedded catalog can introduce SimC action names. The editor reads the same file.
//
//go:embed gear_actions.json
var gearCatalog []byte

type gearButton struct {
	Generator  string
	Key        string
	Spell      int
	TalentNode int
	BaseSpell  int
}

var builds = func() map[string][]gearButton {
	var b map[string][]gearButton
	if err := json.Unmarshal(gearCatalog, &b); err != nil {
		panic(err)
	}
	return b
}()

// Separate transport mode so older workers cannot silently run a default APL.
const ActionListModePolicy ActionListMode = "gear-policy"

func (input SimulationInput) gearMode() bool {
	return input.ActionListMode == ActionListModeNative || input.ActionListMode == ActionListModePolicy
}

type CombatPolicy struct {
	QueueLagMs          *int         `json:"queueLagMs,omitempty"`
	InvulnerableSeconds *int         `json:"invulnerableSeconds,omitempty"`
	MovementYards       *int         `json:"movementYards,omitempty"`
	Version             int          `json:"version"`
	Edition             string       `json:"edition"`
	Spec                string       `json:"spec"`
	Mode                string       `json:"mode"`
	Rules               []CombatRule `json:"rules"`
	Trinkets            bool         `json:"trinkets"`
	Consumables         bool         `json:"consumables"`
	Buffs               []string     `json:"buffs"`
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
		field, hi = "time", 600
	case "remaining":
		field, hi = "fight_remains", 600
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

// Keep draft parsing separate from admission so stored configurations
// can be reopened and repaired without silently adding unselected actions.
func (p *CombatPolicy) missingGenerator() bool {
	for _, b := range builds[p.Spec] {
		if b.Generator == "" {
			continue
		}
		has := func(k string) bool {
			return slices.ContainsFunc(p.Rules, func(r CombatRule) bool { return r.Ability == k })
		}
		if has(b.Key) && !has(b.Generator) {
			return true
		}
	}
	return false
}

func (p *CombatPolicy) compile() ([]string, error) {
	if p == nil || p.Version != 1 || p.Edition != "retail" || (p.Spec != "fury-warrior" && len(builds[p.Spec]) == 0) ||
		(p.Mode != "priority" && p.Mode != "set") || len(p.Rules) < 1 || len(p.Rules) > 7 ||
		len(p.Buffs) > 1 || (len(p.Buffs) == 1 && p.Buffs[0] != "raid") {
		return nil, errCombatPolicy
	}
	buttons := builds[p.Spec]
	selected := map[string][]string{}
	for _, r := range p.Rules {
		if len(buttons) > 0 {
			if !slices.ContainsFunc(buttons, func(b gearButton) bool { return r.Ability == b.Key }) {
				return nil, errCombatPolicy
			}
		} else {
			switch r.Ability {
			case "recklessness", "avatar", "bloodthirst", "raging-blow", "rampage", "whirlwind", "execute":
			default:
				return nil, errCombatPolicy
			}
		}
		if _, ok := selected[r.Ability]; ok || len(r.Conditions) > 8 {
			return nil, errCombatPolicy
		}
		selected[r.Ability] = nil
		for _, c := range r.Conditions {
			if len(buttons) > 0 && (c.Kind == "buff" || c.Kind == "rage") {
				return nil, errCombatPolicy
			}
			condition, err := c.expression()
			if err != nil {
				return nil, err
			}
			selected[r.Ability] = append(selected[r.Ability], condition)
		}
	}
	args := []string{"default_actions=0", "optimal_raid=" + strconv.Itoa(len(p.Buffs)),
		"actions.precombat=snapshot_stats"}
	if p.QueueLagMs != nil || p.MovementYards != nil || p.InvulnerableSeconds != nil {
		if p.Spec != "fury-warrior" && p.Spec != "fire-mage" {
			return nil, errCombatPolicy
		}
	}
	if p.QueueLagMs != nil {
		ms := *p.QueueLagMs
		if ms != 50 && ms != 150 && ms != 300 {
			return nil, errCombatPolicy
		}
		args = append(args, "queue_lag="+strconv.FormatFloat(float64(ms)/1000, 'f', 3, 64))
	}
	// One event per fight. Keep the primary target selected, including in
	// multi-target fights. SimC clears debuffs when invulnerability starts.
	if p.InvulnerableSeconds != nil {
		seconds := *p.InvulnerableSeconds
		if p.MovementYards != nil || (seconds != 3 && seconds != 6 && seconds != 10) {
			return nil, errCombatPolicy
		}
		args = append(args, "raid_events=invulnerable,first=10,cooldown=900,retarget=0,duration="+strconv.Itoa(seconds))
	}
	// One forced movement event at 10s, inside the shortest gear encounter.
	// SimC computes actual travel and return times from each candidate's speed.
	if p.MovementYards != nil {
		distance := *p.MovementYards
		if distance != 14 && distance != 28 && distance != 42 {
			return nil, errCombatPolicy
		}
		args = append(args, "raid_events=movement,name=away_"+strconv.Itoa(distance)+",first=10,cooldown=900,direction=away,distance="+strconv.Itoa(distance))
	}
	ref := supportedSpecs[p.Spec]
	switch p.Spec {
	case "fury-warrior":
		args = append(args, "actions.precombat+=/berserker_stance,toggle=on")
	case "shadow-priest":
		args = append(args, "actions.precombat+=/shadowform,if=!buff.shadowform.up")
	case "feral-druid":
		args = append(args, "actions.precombat+=/cat_form,if=!buff.cat_form.up")
	}
	if ref.Class == "warlock" || p.Spec == "beast-mastery-hunter" || p.Spec == "survival-hunter" {
		args = append(args, "actions.precombat+=/summon_pet")
	}
	first := len(args)
	if ref.Class == "hunter" && p.Spec != "survival-hunter" {
		args = append(args, "actions+=/auto_shot")
	} else if ref.Role == "attack" {
		args = append(args, "actions+=/auto_attack")
	}
	if p.Trinkets {
		args = append(args, "actions+=/use_item,slot=trinket1", "actions+=/use_item,slot=trinket2")
	}
	if p.Consumables {
		potion := "actions+=/potion"
		if p.Spec == "fury-warrior" {
			potion += ",if=buff.recklessness.up|fight_remains<25"
		}
		args = append(args, "potion=lights_potential_2", potion)
	} else {
		args = append(args, "potion=disabled", "flask=disabled", "food=disabled", "augmentation=disabled")
	}
	add := func(key string, extra ...string) {
		conditions, ok := selected[key]
		if !ok {
			return
		}
		suffix := ""
		if conditions = append(extra, conditions...); len(conditions) > 0 {
			suffix = ",if=" + strings.Join(conditions, "&")
		}
		// SimC marks the base attack unavailable while Reckless Abandon
		// replaces it. Both forms share the button's priority and conditions.
		if p.Spec == "fury-warrior" {
			switch key {
			case "bloodthirst":
				args = append(args, "actions+=/bloodbath"+suffix)
			case "raging-blow":
				args = append(args, "actions+=/crushing_blow"+suffix)
			}
		}
		args = append(args, "actions+=/"+strings.ReplaceAll(key, "-", "_")+suffix)
	}
	if p.Mode == "priority" {
		for _, r := range p.Rules {
			add(r.Ability)
		}
	} else if len(buttons) > 0 {
		// The catalog follows class priorities. Optional guards prevent refreshing a DoT
		// every GCD or spending a finisher on the first resource point.
		for _, b := range buttons {
			switch b.Key {
			case "moonfire", "shadow-word-pain", "agony", "flame-shock":
				add(b.Key, "dot."+strings.ReplaceAll(b.Key, "-", "_")+".refreshable")
			case "pyroblast":
				if _, ok := selected["fireball"]; ok {
					add(b.Key, "buff.hot_streak.react")
				} else {
					add(b.Key)
				}
			case "ice-lance":
				if _, ok := selected["frostbolt"]; ok {
					add(b.Key, "buff.fingers_of_frost.react")
				} else {
					add(b.Key)
				}
			case "dispatch", "eviscerate", "envenom", "ferocious-bite":
				add(b.Key, "combo_points>=5")
			case "arcane-barrage":
				_, blast := selected["arcane-blast"]
				_, orb := selected["arcane-orb"]
				if blast || orb {
					add(b.Key, "buff.arcane_charge.stack>=4")
				} else {
					add(b.Key)
				}
			default:
				add(b.Key)
			}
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
	for n := first; n < len(args); n++ {
		if strings.HasPrefix(args[n], "actions+=/") {
			args[n] = "actions=" + strings.TrimPrefix(args[n], "actions+=/")
			break
		}
	}
	return args, nil
}
