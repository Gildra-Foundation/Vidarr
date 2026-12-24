package rotationlab

import (
	"context"
	"errors"

	"github.com/google/uuid"
)

func isAuctionMeasurement(input SimulationInput) bool {
	return input.gearMode() &&
		(input.Precision == auctionQuickProbePrecision || input.Precision == auctionCandidatePrecision || input.Precision == auctionFinalistPrecision || input.Precision == auctionConfirmPrecision)
}

type healerDamageModel struct {
	actor              string
	experimentalPriest bool
	blizzardAPL        bool
}

func (m healerDamageModel) limited() bool { return m.experimentalPriest || m.blizzardAPL }

// Holy Priest's default APL references divine_star, which cannot be
// created on Live 18428cd. Preservation's default list is empty.
var healerDamageModels = map[string]healerDamageModel{
	"restoration-druid":   {actor: "Restoration Druid"},
	"restoration-shaman":  {actor: "Restoration Shaman"},
	"discipline-priest":   {actor: "Discipline Priest", experimentalPriest: true},
	"holy-priest":         {actor: "Holy Priest", experimentalPriest: true, blizzardAPL: true},
	"preservation-evoker": {actor: "Preservation Evoker", blizzardAPL: true},
}

// Only the personal damage component of these native APLs has been
// checked. Never opt a healing or rotation request into this path.
func healerAuctionDamage(input SimulationInput) bool {
	_, ok := healerDamageModels[input.Spec]
	return ok &&
		isAuctionMeasurement(input) && input.ActionListMode == ActionListModeNative &&
		input.Armory != nil && input.CombatPolicy == nil && input.tankProfile == ""
}

// Auction scoring needs native uncertainty, not the editor's playback data.
// Keep the established result envelope so database-backed workers can persist
// these runs with the same ID, context and engine metadata as full simulations.
func (e *SimCEngine) simulateMeasurement(ctx context.Context, input SimulationInput) (SimulationResult, error) {
	var tank *TankMetrics
	m, weights := e.weightedBaseline(ctx, input)
	if weights == nil {
		if err := ctx.Err(); err != nil {
			return SimulationResult{}, err
		}
		var warning bool
		payload, err := e.runReportWithDiagnostics(ctx, input, nil, nil, &warning)
		if err != nil {
			return SimulationResult{}, err
		}
		budget := e.iterationBudget(input)
		measurements, err := parseSimulationBatchBudgets(input, payload, 1, budget, budget, warning)
		if err != nil {
			return SimulationResult{}, err
		}
		m = measurements[0]
		if input.tankProfile != "" {
			tank, err = readTankMetrics(payload, input.tankProfile, &input)
			if err == nil && m.Engine == roleEngineLabel && (tank.DTPSStandardError == nil || tank.Samples != m.Iterations-1) {
				return SimulationResult{}, errors.New("unverified native tank samples")
			}
			if err != nil {
				return SimulationResult{}, err
			}
		}
	}
	return measurementResult(input, m, weights, tank), nil
}

func measurementResult(input SimulationInput, m batchMeasurement, weights *auctionStatWeights, tank *TankMetrics) SimulationResult {
	baselineIncluded := false
	source, notice := "simulationcraft-default-apl", "SimulationCraft measured the character gear with its maintained default action priority list."
	if input.CombatPolicy != nil {
		source, notice = "user-priority-model", "SimulationCraft measured the character gear with the selected combat policy."
	}
	if model := healerDamageModels[input.Spec]; model.limited() {
		if model.blizzardAPL {
			source, notice = "simulationcraft-blizzard-apl", "SimulationCraft used the Blizzard action list. Item activations and multi-target attacks may be missing."
		}
		if model.experimentalPriest {
			notice += " SimulationCraft support for this specialization is experimental."
		}
	}
	if healerAuctionDamage(input) || input.Spec == "augmentation-evoker" || (supportedSpecs[input.Spec].Role == "tank" && tank == nil) {
		notice += " Personal DPS only. Healing, mitigation and damage contributed to allies are not ranked."
	}
	return SimulationResult{
		ModelWarning: m.ModelWarning, Tank: tank, AuctionWeights: weights, ID: uuid.NewString(), Status: "completed", Engine: m.Engine,
		Scenario: input.Scenario, FightLengthSeconds: input.FightLengthSeconds, Targets: input.Targets,
		DPS: m.DPS, DPSMean: m.DPSMean, DPSError: m.DPSError, Iterations: m.Iterations, Confidence: m.Confidence,
		FuryWithoutLeechHealing: input.Armory != nil && input.GearChange == nil && len(input.GearChanges) == 0 && m.furyWithoutLeechHealing,
		BaselineIncluded:        &baselineIncluded,
		ModelNotice:             notice,
		Accuracy:                Accuracy{Mode: "simulationcraft-armory", RotationSource: source},
	}
}
