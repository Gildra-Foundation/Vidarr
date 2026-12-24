package rotationlab

import (
	"context"
	"encoding/json"
	"fmt"
	"time"
)

// Marginal DPS around this exact native actor, not a cross-character stat table.
// Each side is measured separately so that crossing a rating threshold, a
// cooldown breakpoint or a class cap need not have the same value in reverse.
type auctionStatWeights struct {
	Spec    string `json:"spec"`
	Primary string `json:"primary"`
	Step    int    `json:"step"`
	// [loss per point removed, gain per point added], in native rating units.
	Slopes map[string][2]float64 `json:"slopes"`
	// Joint gain beyond the two single gains at (+Step,+Step), in DPS.
	PairResiduals map[string]float64 `json:"pairResiduals"`
	// Buffed raw ratings in crit, haste, mastery, versatility order.
	RatingOrigin *[4]float64 `json:"ratingOrigin90V1,omitempty"`
}

func auctionPrimary(spec string) string {
	ref, ok := supportedSpecs[spec]
	if !ok || spec == "augmentation-evoker" {
		return ""
	}
	switch ref.Role {
	case "spell":
		return "intellect"
	case "attack":
		switch ref.Class {
		case "warrior", "deathknight", "paladin":
			return "strength"
		case "hunter", "rogue", "druid", "monk", "shaman", "demonhunter":
			return "agility"
		}
	}
	return ""
}

const auctionStatStep = 150

func auctionStatProbes(primary string) ([]string, []batchCandidate) {
	axes := []string{primary, "crit_rating", "haste_rating", "mastery_rating", "versatility_rating"}
	// The primary row stays untouched. Only fixed internal actor options enter
	// the profilesets. No item, expression or option comes from the HTTP caller.
	rows := make([]batchCandidate, 1, 17)
	for _, axis := range axes {
		for _, delta := range []int{-auctionStatStep, auctionStatStep} {
			rows = append(rows, batchCandidate{ownedLines: []string{fmt.Sprintf("enchant_%s=%d", axis, delta)}})
		}
	}
	// Skip the primary attribute. Secondary pairs are ordered by the
	// axes above, independent of Go map iteration or SimC report order.
	for i := 1; i < len(axes); i++ {
		for j := i + 1; j < len(axes); j++ {
			rows = append(rows, batchCandidate{ownedLines: []string{
				fmt.Sprintf("enchant_%s=%d", axes[i], auctionStatStep),
				fmt.Sprintf("enchant_%s=%d", axes[j], auctionStatStep),
			}})
		}
	}
	return axes, rows
}

func (e *SimCEngine) weightedBaseline(ctx context.Context, input SimulationInput) (batchMeasurement, *auctionStatWeights) {
	primary := auctionPrimary(input.Spec)
	if !input.auctionWeights || input.Precision != auctionCandidatePrecision || input.Armory == nil || input.GearChange != nil || primary == "" {
		return batchMeasurement{}, nil
	}
	// The planner may explicitly calibrate a changed leader. profileForInput
	// writes its validated GearChanges to the primary profile before every
	// stat probe inherits it. Ordinary candidate calls omit the opt-in header.
	// Optional calibration must leave room for an ordinary baseline on slow workers.
	probeCtx, cancel := context.WithTimeout(ctx, 12*time.Second)
	defer cancel()
	axes, rows := auctionStatProbes(primary)
	primaryBudget := e.iterationBudget(input)
	probeBudget := primaryBudget
	if input.FightLengthSeconds > 120 || input.Targets > 1 {
		// Retain the normal 100-iteration baseline. Compare shorter probes only
		// to a separate control using exactly their own random sequence.
		probeBudget = 32
		control := batchCandidate{ownedLines: []string{"enchant_crit_rating=0"}}
		rows = append([]batchCandidate{{}, control}, rows[1:]...)
		for i := 1; i < len(rows); i++ {
			rows[i].ownedLines = append(rows[i].ownedLines, "iterations=32")
		}
	}
	var warning bool
	payload, err := e.runReportWithDiagnostics(probeCtx, input, rows, nil, &warning)
	if err != nil {
		return batchMeasurement{}, nil
	}
	values, err := parseSimulationBatchBudgets(input, payload, len(rows), probeBudget, primaryBudget, warning)
	if err != nil {
		return batchMeasurement{}, nil
	}
	baseline := values[0]
	if probeBudget != primaryBudget {
		values = values[1:]
	}
	weights := auctionMarginals(input.Spec, axes, values)
	weights.RatingOrigin = auctionRatingOrigin(input, payload)
	return baseline, weights
}

// Only the three held-out specializations and the calibrated DBC use this
// curve. Missing snapshot fields keep the original directional estimator.
func auctionRatingOrigin(input SimulationInput, payload []byte) *[4]float64 {
	if input.Targets != 1 || input.Scenario != "single-target" || input.FightLengthSeconds != 120 {
		return nil
	}
	switch input.Spec {
	case "fury-warrior", "fire-mage", "shadow-priest":
	default:
		return nil
	}
	var report struct {
		Version  string `json:"version"`
		Revision string `json:"git_revision"`
		Sim      struct {
			Players []struct {
				Level int `json:"level"`
				Data  struct {
					Buffed struct {
						Stats map[string]*float64 `json:"stats"`
					} `json:"buffed_stats"`
				} `json:"collected_data"`
			} `json:"players"`
		} `json:"sim"`
	}
	if json.Unmarshal(payload, &report) != nil || report.Version != "1210-01" || report.Revision != "18428cd" ||
		len(report.Sim.Players) != 1 || report.Sim.Players[0].Level != 90 {
		return nil
	}
	var result [4]float64
	for i, k := range []string{"crit_rating", "haste_rating", "mastery_rating", "versatility_rating"} {
		x := report.Sim.Players[0].Data.Buffed.Stats[k]
		if x == nil || *x < 0 {
			return nil
		}
		result[i] = *x
	}
	return &result
}

func auctionMarginals(spec string, axes []string, values []batchMeasurement) *auctionStatWeights {
	weights := &auctionStatWeights{Spec: spec, Primary: axes[0], Step: auctionStatStep, Slopes: make(map[string][2]float64)}
	for i, axis := range axes {
		lo, hi := values[2*i+1], values[2*i+2]
		weights.Slopes[axis] = [2]float64{(values[0].DPSMean - lo.DPSMean) / auctionStatStep, (hi.DPSMean - values[0].DPSMean) / auctionStatStep}
	}
	weights.PairResiduals = make(map[string]float64, 6)
	k := 1 + 2*len(axes)
	for i := 1; i < len(axes); i++ {
		for j := i + 1; j < len(axes); j++ {
			weights.PairResiduals[axes[i]+"+"+axes[j]] = values[k].DPSMean - values[2*i+2].DPSMean - values[2*j+2].DPSMean + values[0].DPSMean
			k++
		}
	}
	return weights
}
