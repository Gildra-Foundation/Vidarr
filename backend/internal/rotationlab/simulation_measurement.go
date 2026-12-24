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

// Only the personal damage component of these native APLs has been
// checked. Never opt a healing or rotation request into this path.
func restorationDamage(input SimulationInput) bool {
	return (input.Spec == "restoration-druid" || input.Spec == "restoration-shaman") &&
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
	if restorationDamage(input) || input.Spec == "augmentation-evoker" || (supportedSpecs[input.Spec].Role == "tank" && tank == nil) {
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
