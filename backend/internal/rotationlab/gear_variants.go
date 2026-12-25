package rotationlab

import (
	"context"
	"crypto/sha256"
	"encoding/json"
	"errors"
	"fmt"
	"math"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"time"

	"github.com/Gildra-Foundation/Gildra/backend/internal/httpjson"
)

const maxVariantBatchSize = 64

type GearVariantRequest struct {
	Spec           string             `json:"spec"`
	CharacterLevel int                `json:"characterLevel"`
	Variants       []GearVariantInput `json:"variants"`
}
type GearVariantInput struct {
	Key    string     `json:"key"`
	Change GearChange `json:"change"`
}

// API v3 socket colors are normalized GemType masks. SimC's raw report v2
// exports ItemSparse SocketType indices; those must never be exposed as masks.
// Unknown enhancement fields are omitted; zero requires verified metadata.
type GearVariantEnhancements struct {
	Status                 string `json:"status"`
	SocketColors           []int  `json:"socketColors,omitempty"`
	SocketCount            *int   `json:"socketCount,omitempty"`
	SocketBonusID          *int   `json:"socketBonusId,omitempty"`
	RequiredProfessionID   *int   `json:"requiredProfessionId,omitempty"`
	RequiredProfessionRank *int   `json:"requiredProfessionRank,omitempty"`
}

type GearVariantMetadata struct {
	MetadataVersion         int                     `json:"metadataVersion"`
	Enhancements            GearVariantEnhancements `json:"enhancements"`
	Key                     string                  `json:"key"`
	ItemID                  int                     `json:"itemId"`
	ItemLevel               int                     `json:"itemLevel"`
	RequiredLevel           int                     `json:"requiredLevel"`
	InventoryType           int                     `json:"inventoryType"`
	ItemClassID             int                     `json:"itemClassId"`
	ItemSubclassID          int                     `json:"itemSubclassId"`
	Quality                 int                     `json:"quality"`
	UniqueEquipped          bool                    `json:"uniqueEquipped"`
	SetID                   int                     `json:"setId"`
	NativeCraftedSymmetryV1 *[]int                  `json:"nativeCraftedSymmetryV1,omitempty"`
	NativeSuffixProgramV1   string                  `json:"nativeSuffixProgramV1,omitempty"`
	NativeWeaponCurveV1     *[3]int                 `json:"nativeWeaponCurveV1,omitempty"`
	NativeArmorCurveV1      *[3]int                 `json:"nativeArmorCurveV1,omitempty"`
	NativeDropCurveV1       *[3]int                 `json:"nativeDropCurveV1,omitempty"`
	NativeContentTuningV1   *[2]int                 `json:"nativeContentTuningV1,omitempty"`
	NativeScalingInputsV1   *[4]int                 `json:"nativeScalingInputsV1,omitempty"`
	AppliedStatsV1          []float64               `json:"appliedStatsV1,omitempty"`
	NativeIgnoredRingUseV1  *[]int                  `json:"nativeIgnoredRingUseV1,omitempty"`
	NativeItemEffectsV1     *NativeItemEffects      `json:"nativeItemEffectsV1,omitempty"`
	NativeNoItemEffects     bool                    `json:"nativeNoItemEffects,omitempty"`
	Stats                   map[string]float64      `json:"stats"`
	Weapon                  *GearVariantWeapon      `json:"weapon,omitempty"`
	Error                   string                  `json:"error,omitempty"`
}
type GearVariantWeapon struct {
	// Before endpoint rounding. DPS remains the player-facing tooltip value.
	CombatDPS    float64 `json:"combatDps,omitempty"`
	MinDamage    float64 `json:"minDamage"`
	MaxDamage    float64 `json:"maxDamage"`
	DPS          float64 `json:"dps"`
	SpeedSeconds float64 `json:"speedSeconds"`
}

func validGearVariantWeapon(weapon *GearVariantWeapon) bool {
	if weapon == nil || weapon.MinDamage < 0 || weapon.MaxDamage < weapon.MinDamage || weapon.DPS < 0 || weapon.CombatDPS < 0 || weapon.SpeedSeconds <= 0 {
		return false
	}
	for _, value := range []float64{weapon.MinDamage, weapon.MaxDamage, weapon.DPS, weapon.SpeedSeconds, weapon.CombatDPS} {
		if math.IsNaN(value) || math.IsInf(value, 0) {
			return false
		}
	}
	// A rounded zero needs independent positive combat evidence. The
	// unrounded average damage cannot exceed the maximum before rounding.
	if weapon.MaxDamage == 0 {
		return weapon.DPS == 0 && weapon.CombatDPS > 0 && weapon.CombatDPS*weapon.SpeedSeconds < 0.5
	}
	return weapon.DPS > 0
}

type GearVariantResponse struct {
	Engine   string                `json:"engine"`
	Variants []GearVariantMetadata `json:"variants"`
}

var variantKeyPattern = regexp.MustCompile(`^[a-zA-Z0-9:_-]{1,160}$`)

func validateVariantRequest(input GearVariantRequest) error {
	if _, ok := supportedSpecs[input.Spec]; !ok || input.CharacterLevel < 1 || input.CharacterLevel > 90 || len(input.Variants) < 1 || len(input.Variants) > maxVariantBatchSize {
		return errors.New("invalid variant request")
	}
	seen := map[string]bool{}
	for _, v := range input.Variants {
		if !variantKeyPattern.MatchString(v.Key) || seen[v.Key] {
			return errors.New("invalid variant key")
		}
		seen[v.Key] = true
		if err := validateGearChanges([]GearChange{v.Change}, true); err != nil {
			return err
		}
	}
	return nil
}

// ResolveGearVariants asks the same offline engine used by DPS comparisons to
// resolve actual item stats/requirements. No client-supplied ilvl or stats exist.
func (e *SimCEngine) ResolveGearVariants(ctx context.Context, input GearVariantRequest) (GearVariantResponse, error) {
	if err := validateVariantRequest(input); err != nil {
		return GearVariantResponse{}, err
	}
	if err := ctx.Err(); err != nil {
		return GearVariantResponse{}, err
	}
	binary, _ := os.Stat(e.binary)
	keys := gearVariantKeys(input)
	hits := e.variants.lookup(binary, keys)
	out := GearVariantResponse{Variants: make([]GearVariantMetadata, len(keys))}
	missing := input
	missing.Variants = nil
	var positions []int
	first := make(map[gearVariantKey]int)
	aliases := make(map[int]int)
	var missingKeys []gearVariantKey
	for i, hit := range hits {
		if hit.engine != "" {
			if err := json.Unmarshal(hit.row, &out.Variants[i]); err != nil {
				return GearVariantResponse{}, err
			}
			out.Variants[i].Key = input.Variants[i].Key
			out.Engine = hit.engine
			continue
		}
		if source, ok := first[keys[i]]; ok {
			aliases[i] = source
			continue
		}
		first[keys[i]] = i
		positions = append(positions, i)
		missingKeys = append(missingKeys, keys[i])
		missing.Variants = append(missing.Variants, input.Variants[i])
	}
	if len(positions) == 0 {
		return out, ctx.Err()
	}
	if err := e.acquire(ctx); err != nil {
		return GearVariantResponse{}, err
	}
	defer e.release()
	ctx, cancel := context.WithTimeout(ctx, 60*time.Second)
	defer cancel()
	resolved, err := e.resolveVariantBatch(ctx, missing)
	if err != nil {
		return GearVariantResponse{}, err
	}
	if out.Engine != "" && resolved.Engine != "" && out.Engine != resolved.Engine {
		return GearVariantResponse{}, errors.New("native variant engine changed")
	}
	if resolved.Engine != "" {
		out.Engine = resolved.Engine
	}
	for n, i := range positions {
		out.Variants[i] = resolved.Variants[n]
	}
	for alias, source := range aliases {
		// Give each caller-owned row independent maps and slices as on cache hits.
		data, err := json.Marshal(out.Variants[source])
		if err != nil {
			return GearVariantResponse{}, err
		}
		if err := json.Unmarshal(data, &out.Variants[alias]); err != nil {
			return GearVariantResponse{}, err
		}
		out.Variants[alias].Key = input.Variants[alias].Key
	}
	after, _ := os.Stat(e.binary)
	if !sameVariantBinary(binary, after) && binary != nil {
		return GearVariantResponse{}, errors.New("native variant executable changed")
	}
	e.variants.store(binary, missingKeys, resolved)
	return out, ctx.Err()
}
func (e *SimCEngine) resolveVariantBatch(ctx context.Context, input GearVariantRequest) (GearVariantResponse, error) {
	out, err := e.runVariantBatch(ctx, input)
	if err == nil {
		return out, nil
	}
	if ctx.Err() != nil {
		return GearVariantResponse{}, ctx.Err()
	}
	if errors.Is(err, errVariantMetadataMissing) {
		return GearVariantResponse{}, err
	}
	if !errors.Is(err, errVariantItemRejected) && !(len(input.Variants) > 1 && errors.Is(err, errVariantReportTooLarge)) {
		return GearVariantResponse{}, err
	}
	if len(input.Variants) == 1 {
		return GearVariantResponse{Variants: []GearVariantMetadata{{Key: input.Variants[0].Key, ItemID: input.Variants[0].Change.ItemID, Enhancements: GearVariantEnhancements{Status: "unknown"}, Error: "item_resolution_failed"}}}, nil
	}
	mid := len(input.Variants) / 2
	left := input
	left.Variants = input.Variants[:mid]
	right := input
	right.Variants = input.Variants[mid:]
	a, err := e.resolveVariantBatch(ctx, left)
	if err != nil {
		return out, err
	}
	b, err := e.resolveVariantBatch(ctx, right)
	if err != nil {
		return out, err
	}
	if a.Engine != "" && b.Engine != "" && a.Engine != b.Engine {
		return out, errors.New("simulation_version_changed")
	}
	if a.Engine == "" {
		a.Engine = b.Engine
	}
	a.Variants = append(a.Variants, b.Variants...)
	return a, nil
}

var errVariantMetadataMissing = errors.New("variant_metadata_worker_upgrade_required")
var errVariantReportTooLarge = errors.New("variant_report_too_large")
var errVariantItemRejected = errors.New("variant_item_rejected")

func variantReportSlot(slot string) string {
	switch slot {
	case "shoulder":
		return "shoulders"
	case "wrist":
		return "wrists"
	default:
		return slot
	}
}

func (e *SimCEngine) runVariantBatch(ctx context.Context, input GearVariantRequest) (GearVariantResponse, error) {
	dir, err := os.MkdirTemp("", "gildra-item-resolve-")
	if err != nil {
		return GearVariantResponse{}, err
	}
	defer os.RemoveAll(dir)
	ref := supportedSpecs[input.Spec]
	// Probe the actual auction item. Class-default weapon oils are a combat
	// profile choice and would add their ratings to the resolved item vector.
	var profile strings.Builder
	// SimC validates the priest specialization even for a wait-only item probe.
	if healerDamageModels[input.Spec].experimentalPriest {
		profile.WriteString("allow_experimental_specializations=1\n")
	}
	slots := make([]string, len(input.Variants))
	for i, v := range input.Variants {
		slots[i] = variantReportSlot(v.Change.Slot)
		fmt.Fprintf(&profile, "%s=gildra_variant_%d\nspec=%s\nlevel=%d\nrace=%s\nrole=attack\nload_default_gear=1\ntemporary_enchant=disabled\nactions=wait,sec=1\n%s\n", ref.Class, i, ref.Spec, input.CharacterLevel, ref.Race, serializeGearChange(v.Change))
		// The default Frost DK carries two weapons. Its off-hand conflicts
		// with two-handed probes. Never change the actual combat loadout.
		if input.Spec == "frost-death-knight" && v.Change.Slot == "main_hand" {
			profile.WriteString("off_hand=none\n")
		}
	}
	path := filepath.Join(dir, "items.simc")
	report := filepath.Join(dir, "items.json")
	if err = os.WriteFile(path, []byte(profile.String()), 0600); err != nil {
		return GearVariantResponse{}, err
	}
	cmd := exec.CommandContext(ctx, e.binary, path, "iterations=1", "threads=1", "max_time=1", "fixed_time=1", "vary_combat_length=0", "optimal_raid=0", "desired_targets=1", "report_details=1", "json2="+report)
	cmd.Dir = dir
	cmd.Env = append(os.Environ(), "GILDRA_VARIANT_REPORT_SLOTS="+strings.Join(slots, ","))
	// Leave stdout and stderr disconnected. Only the JSON file is consumed.
	if err = runTimedNative(ctx, cmd.Run); err != nil {
		var exitErr *exec.ExitError
		if errors.As(err, &exitErr) {
			return GearVariantResponse{}, fmt.Errorf("%w: %v", errVariantItemRejected, err)
		}
		return GearVariantResponse{}, fmt.Errorf("resolve items: %w", err)
	}
	info, err := os.Stat(report)
	if err != nil {
		return GearVariantResponse{}, err
	}
	if info.Size() > 32<<20 {
		return GearVariantResponse{}, errVariantReportTooLarge
	}
	raw, err := os.ReadFile(report)
	if err != nil {
		return GearVariantResponse{}, err
	}
	return parseVariantReport(raw, input)
}
func parseVariantReport(raw []byte, input GearVariantRequest) (GearVariantResponse, error) {
	var r struct {
		Version string `json:"version"`
		Git     string `json:"git_revision"`
		Sim     struct {
			Players []struct {
				Name string                                `json:"name"`
				Gear map[string]map[string]json.RawMessage `json:"gear"`
			} `json:"players"`
		} `json:"sim"`
	}
	if err := json.Unmarshal(raw, &r); err != nil {
		return GearVariantResponse{}, err
	}
	response := GearVariantResponse{Engine: "SimulationCraft " + r.Version + " · " + r.Git[:min(7, len(r.Git))], Variants: []GearVariantMetadata{}}
	players := map[string]map[string]map[string]json.RawMessage{}
	for _, p := range r.Sim.Players {
		players[p.Name] = p.Gear
	}
	for i, v := range input.Variants {
		gear := players[fmt.Sprintf("gildra_variant_%d", i)]
		item := gear[v.Change.Slot]
		if item == nil {
			item = gear[variantReportSlot(v.Change.Slot)]
		}
		result := GearVariantMetadata{Key: v.Key, ItemID: v.Change.ItemID, Stats: map[string]float64{}, Enhancements: GearVariantEnhancements{Status: "unknown"}}
		if item == nil {
			result.Error = "item_has_no_combat_stats"
			response.Variants = append(response.Variants, result)
			continue
		}
		n := func(key string) int { var value int; _ = json.Unmarshal(item[key], &value); return value }
		result.ItemLevel = n("ilevel")
		reportVersion := n("gildra_metadata_version")
		if reportVersion != 1 && reportVersion != 2 {
			return GearVariantResponse{}, errVariantMetadataMissing
		}
		result.MetadataVersion = reportVersion
		if reportVersion == 2 {
			result.MetadataVersion = 3
			result.NativeItemEffectsV1 = parseItemEffects(r.Git, item)
			result.NativeNoItemEffects = string(item["gildra_no_item_effects"]) == "true" && item["gildra_item_spells_v1"] == nil && item["gildra_item_handlers_v1"] == nil
			if auditedItemRevision(r.Git) && n("inventory_type") == 11 && string(item["gildra_ignored_ring_use_v1"]) == "true" {
				bonuses := append([]int{}, v.Change.BonusIDs...)
				result.NativeIgnoredRingUseV1 = &bonuses
			}
			if nativeCraftedSymmetryV1(r.Git, v.Change.Modifiers, item["gildra_crafted_symmetry_v1"]) {
				// Auction variant IDs may sort bonuses. Bind the proof to the exact
				// order sent to SimC, including an explicitly empty bonus list.
				bonuses := append([]int{}, v.Change.BonusIDs...)
				result.NativeCraftedSymmetryV1 = &bonuses
			}
			if n("item_class") == 4 {
				result.NativeArmorCurveV1 = nativeDropCurveV1(r.Git, v.Change.Modifiers, result.ItemLevel, item["gildra_armor_constant_drop_curve_v1"])
			}
			if n("item_class") == 2 {
				result.NativeWeaponCurveV1 = nativeDropCurveV1(r.Git, v.Change.Modifiers, result.ItemLevel, item["gildra_weapon_drop_curve_v1"])
			}
			result.NativeDropCurveV1 = nativeDropCurveV1(r.Git, v.Change.Modifiers, result.ItemLevel, item["gildra_drop_curve_v1"])
			result.NativeContentTuningV1 = nativeContentTuningV1(r.Git, v.Change.Modifiers, item["gildra_content_tuning_v1"])
			result.NativeScalingInputsV1 = nativeScalingInputsV1(r.Git, item["gildra_scaling_inputs_v1"])
			if result.NativeScalingInputsV1 != nil {
				result.NativeSuffixProgramV1 = nativeSuffixProgramV1(v.Change.BonusIDs, item["gildra_suffix_program_v1"])
			}
			// A missing proof on older binaries leaves exact item identity in force.
			var applied []*float64
			if json.Unmarshal(item["gildra_applied_stats_v1"], &applied) == nil && len(applied) == 46 {
				for _, value := range applied {
					if value == nil {
						result.AppliedStatsV1 = nil
						break
					}
					result.AppliedStatsV1 = append(result.AppliedStatsV1, *value)
				}
			}
		}
		var tuningKnown bool
		_ = json.Unmarshal(item["content_tuning_known"], &tuningKnown)
		var redirectedKnown bool
		_ = json.Unmarshal(item["redirected_stats_known"], &redirectedKnown)
		result.RequiredLevel = n("required_level")
		result.InventoryType = n("inventory_type")
		result.ItemClassID = n("item_class")
		result.ItemSubclassID = n("item_subclass")
		result.Quality = n("quality")
		result.SetID = n("set_id")
		_ = json.Unmarshal(item["unique_equipped"], &result.UniqueEquipped)
		if rawWeapon, present := item["gildra_weapon"]; present {
			// Both endpoints can round to zero. Missing or null endpoints remain invalid.
			weapon := GearVariantWeapon{MinDamage: -1, MaxDamage: -1}
			if json.Unmarshal(rawWeapon, &weapon) != nil || weapon.DPS <= 0 || weapon.SpeedSeconds <= 0 {
				result.Error = "item_variant_unverified"
			} else {
				// Tooltip DPS uses the resolved damage endpoints, as Blizzard's
				// preview does. SimC's raw DBC DPS precedes endpoint rounding.
				// This report conversion does not change any combat mechanics.
				weapon.CombatDPS = weapon.DPS
				weapon.DPS = (weapon.MinDamage/2 + weapon.MaxDamage/2) / weapon.SpeedSeconds
				if validGearVariantWeapon(&weapon) {
					result.Weapon = &weapon
				} else {
					result.Error = "item_variant_unverified"
				}
			}
		}
		if n("id") != v.Change.ItemID || n("unknown_bonus_count") > 0 || !tuningKnown || !redirectedKnown || result.ItemLevel < 1 || result.ItemLevel > 1000 || result.RequiredLevel < 0 || result.RequiredLevel > 90 {
			result.Error = "item_variant_unverified"
		}
		if reportVersion == 2 {
			enhancements, err := parseVariantEnhancements(item)
			if err != nil {
				result.Error = "item_variant_unverified"
			}
			if result.Error == "" {
				result.Enhancements = enhancements
			}
		}
		// Keep the native report's stat names, including hybrid primary stats.
		for _, key := range []string{"strength", "agility", "intellect", "stamina", "stragi", "agiint", "strint", "stragiint", "crit_rating", "haste_rating", "mastery_rating", "versatility_rating", "armor", "bonus_armor", "leech_rating", "avoidance_rating", "speed_rating", "dodge_rating", "parry_rating", "spell_power", "attack_power"} {
			var value float64
			if json.Unmarshal(item[key], &value) == nil {
				result.Stats[key] = value
			}
		}
		response.Variants = append(response.Variants, result)
	}
	return response, nil
}

func nativeCraftedSymmetryV1(revision string, modifiers []ItemModifier, raw json.RawMessage) bool {
	if !auditedItemRevision(revision) {
		return false
	}
	var pair []int
	if json.Unmarshal(raw, &pair) != nil || len(pair) != 2 || pair[0] == pair[1] {
		return false
	}
	var requested [2]int
	for _, m := range modifiers {
		if m.Type != 29 && m.Type != 30 {
			continue
		}
		i := m.Type - 29
		if requested[i] != 0 || (m.Value != 32 && m.Value != 36 && m.Value != 40 && m.Value != 49) {
			return false
		}
		requested[i] = m.Value
	}
	return requested[0] != 0 && requested[1] != 0 && requested[0] == pair[0] && requested[1] == pair[1]
}

func auditedItemRevision(revision string) bool {
	const audited = "18428cd3902412abc8ee274d19567d603e674e66"
	return len(revision) >= 7 && strings.HasPrefix(audited, revision)
}

// Both content-tuning readers in the pinned item parser use only a known
// row's positive level cap. Bind the reported cap to the requested tuning ID.
func nativeDropCurveV1(revision string, modifiers []ItemModifier, level int, raw json.RawMessage) *[3]int {
	if len(raw) == 0 || !auditedItemRevision(revision) || level < 1 {
		return nil
	}
	var values []*int
	if json.Unmarshal(raw, &values) != nil || len(values) != 3 || values[0] == nil || values[1] == nil || values[2] == nil {
		return nil
	}
	drop, tuning := 0, 0
	for _, m := range modifiers {
		switch m.Type {
		case 9:
			drop = m.Value
		case 28:
			tuning = m.Value
		}
	}
	if drop < 1 || drop > 90 || *values[0] != drop || *values[1] != tuning || *values[2] != level {
		return nil
	}
	return &[3]int{drop, tuning, level}
}

func nativeContentTuningV1(revision string, modifiers []ItemModifier, raw json.RawMessage) *[2]int {
	if len(raw) == 0 || !auditedItemRevision(revision) {
		return nil
	}
	var pair []*int
	if json.Unmarshal(raw, &pair) != nil || len(pair) != 2 || pair[0] == nil || pair[1] == nil ||
		*pair[0] <= 0 || *pair[1] < 0 || *pair[1] > 2147483647 {
		return nil
	}
	for _, m := range modifiers {
		if m.Type == 28 && m.Value == *pair[0] {
			return &[2]int{m.Value, *pair[1]}
		}
	}
	return nil
}

// SimC reports an abbreviated revision. Only this revision's local item parser
// was audited for context, drop_level and content_tuning consumers.
func nativeScalingInputsV1(revision string, raw json.RawMessage) *[4]int {
	if !auditedItemRevision(revision) {
		return nil
	}
	var inputs []*int
	if json.Unmarshal(raw, &inputs) != nil || len(inputs) != 4 {
		return nil
	}
	var verified [4]int
	for i, n := range inputs {
		if n == nil || *n < 0 || *n > 2147483647 {
			return nil
		}
		verified[i] = *n
	}
	return &verified
}

// The program is exactly three ordered DBC rows (MOD, MOD, SUFFIX). Require
// the resolver to have seen the same standalone bonus the worker serialized.
func nativeSuffixProgramV1(bonusIDs []int, raw json.RawMessage) string {
	if len(bonusIDs) != 1 || bonusIDs[0] < 1 || bonusIDs[0] > 500 {
		return ""
	}
	var fields []*int32
	if json.Unmarshal(raw, &fields) != nil || len(fields) != 19 {
		return ""
	}
	var program [18]int32
	for i, field := range fields {
		if field == nil {
			return ""
		}
		if i == 0 {
			if int(*field) != bonusIDs[0] {
				return ""
			}
		} else {
			program[i-1] = *field
		}
	}
	if program[0] != 2 || program[6] != 2 || program[12] != 5 {
		return ""
	}
	encoded, _ := json.Marshal(program)
	return fmt.Sprintf("%x", sha256.Sum256(encoded))
}

// Strictly decode raw report v2 fields, normalizing SocketType only once at
// this boundary. Report version and API metadata version are independent.
func parseVariantEnhancements(item map[string]json.RawMessage) (GearVariantEnhancements, error) {
	unknown := GearVariantEnhancements{Status: "unknown"}
	var colors []*int
	if json.Unmarshal(item["socket_colors"], &colors) != nil || len(colors) != 3 {
		return unknown, errors.New("invalid socket colors")
	}
	out := GearVariantEnhancements{Status: "verified", SocketColors: make([]int, 3)}
	count := 0
	for i, color := range colors {
		if color == nil {
			return unknown, errors.New("invalid socket color")
		}
		mask, known := nativeSocketGemMask(*color)
		if !known {
			return unknown, errors.New("invalid socket color")
		}
		out.SocketColors[i] = mask
		if mask != 0 {
			count++
		}
	}
	out.SocketCount = &count
	for key, target := range map[string]**int{
		"socket_bonus_id":          &out.SocketBonusID,
		"required_profession_id":   &out.RequiredProfessionID,
		"required_profession_rank": &out.RequiredProfessionRank,
	} {
		if json.Unmarshal(item[key], target) != nil || *target == nil || **target < 0 || int64(**target) > 2147483647 {
			return unknown, errors.New("invalid enhancement requirement")
		}
	}
	if *out.RequiredProfessionID == 0 && *out.RequiredProfessionRank != 0 {
		return unknown, errors.New("invalid profession requirement")
	}
	return out, nil
}

// ItemSparse SocketType -> GemProperties Type mask. Source: TrinityCore
// c4192c00729bfb1edf9d68dcb88e0a33b4c53e33 ItemTemplate.cpp
// SocketColorToGemTypeMask and ItemTemplate.h SocketColor:
// https://github.com/TrinityCore/TrinityCore/blob/c4192c00729bfb1edf9d68dcb88e0a33b4c53e33/src/server/game/Entities/Item/ItemTemplate.cpp#L25
// Pinned SimC 18428cd copies ItemSparse socket_color directly and bonus type
// ITEM_BONUS_SOCKET assigns value_2 to the same field (sc_item_data.cpp).
// Live item 240948 and bonus 1808/13695 witnesses use index 7 for PRISMATIC.
// In particular raw 14 is FIRE (0x1000), never the prismatic mask 14.
func nativeSocketGemMask(socketType int) (int, bool) {
	masks := [...]int{
		0, 1, 2, 4, 8, 0x10, 0x20, 14,
		0x40, 0x80, 0x100, 0x200, 0x400, 0x800, 0x1000, 0x2000,
		0x4000, 0x8000, 0x10000, 0x20000, 0x40000, 0x80000,
		0x700000, 0x800000, 0x1000000, 0x2000000, 0x4000000,
		0x8000000, 0x10000000, 0x20000000, 0x40000000,
	}
	if socketType < 0 || socketType >= len(masks) {
		return 0, false
	}
	return masks[socketType], true
}

func (h *WorkerHandler) resolveVariants(w http.ResponseWriter, r *http.Request) {
	engine := h.farmEngine(w, r)
	if engine == nil {
		return
	}
	resolver, ok := engine.(interface {
		ResolveGearVariants(context.Context, GearVariantRequest) (GearVariantResponse, error)
	})
	if !ok {
		writeProblem(w, 501, "variant_resolution_unavailable", "item variant resolution unavailable")
		return
	}
	r.Body = http.MaxBytesReader(w, r.Body, 128<<10)
	decoder := json.NewDecoder(r.Body)
	decoder.DisallowUnknownFields()
	var input GearVariantRequest
	if decoder.Decode(&input) != nil || validateVariantRequest(input) != nil {
		writeProblem(w, 400, "invalid_variant_request", "invalid item variant request")
		return
	}
	result, err := resolver.ResolveGearVariants(r.Context(), input)
	if err != nil {
		code := "variant_resolution_unavailable"
		if errors.Is(err, ErrSimulationBusy) {
			w.Header().Set("Retry-After", "1")
		}
		if errors.Is(err, errVariantMetadataMissing) {
			code = "variant_metadata_worker_upgrade_required"
		}
		writeProblem(w, http.StatusServiceUnavailable, code, code)
		return
	}
	// Completely unresolved batches carry no facts and no native label.
	if r.Header.Get(roleBuildHeader) != "" && result.Engine == "" {
		for _, row := range result.Variants {
			if row.Error == "" {
				writeProblem(w, 503, "farm_build_mismatch", "missing farm revision")
				return
			}
		}
		w.Header().Set(roleBuildHeader, roleBuild)
	} else if !confirmFarmBuild(w, r, result.Engine) {
		return
	}
	w.Header().Set("X-Gildra-Variant-Batch-Limit", strconv.Itoa(maxVariantBatchSize))
	w.Header().Set("X-Gildra-Engine", "simulationcraft")
	httpjson.Write(w, http.StatusOK, httpjson.PrivateNoStore, result)
}
